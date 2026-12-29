// A recording, PDF, text or Markdown file shared from another app (#114), or a recording
// uploaded or made on the Notes page (#520), or made from an item's "+ Add" form (#515). It is saved
// as a new item, as before, or put under an existing item picked here. A recording
// is transcribed when it is saved, with the model picked here; kept, it is an item with its audio, and the
// transcript is a note under it (#506).
import { api } from '../../api.js';
import { showToast } from '../../toast.js';
import { errorReason } from './add-files.js';
import { attachPickerGetId, attachPickerReset } from './picker.js';

const PREFIX = 'share-file';

let pending = null;  // { file, audio, saveNew, saved, under, playing }
let saving = false;
let wired = false;

const $ = id => document.getElementById(id);

const size = n => n < 1048576 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1048576).toFixed(1)} MB`;

// `saveNew(file, { keep, model })` saves it as a new item, the way a share did before,
// keeping a recording's audio if `keep` and transcribing it with `model` ('' for the
// server's default), and tells whether it was saved; `saved(response)` runs once it is saved under an item. `under`,
// { id, title }, is the item it goes under, if that is already known: the box then names it and doesn't ask. `heading` names what
// it is, if not a share. `recorded` is the length of a recording just made here, such as
// "1:24": nothing else holds it yet, so it can be played first, Cancel says Discard, and
// only Save or Discard closes the box.
//
// One share at a time, by design: a newer share replaces the one open, as the text and
// image share dialogs do, even while that one saves. What a share arriving meanwhile
// should do is undecided and out of scope for #114; it is #436, under the model gate.
// Until then the working message can be wrong when two shares overlap: the owner chose
// to leave that to #436 rather than track each save here (#511), and likewise a share from
// another app replacing a recording just made and not yet saved (#521).
export function openShareFile(file, { audio = false, saveNew, saved, under = null, heading, recorded }) {
  wire();
  stopPlaying();
  pending = { file, audio, saveNew, saved, under, playing: recorded ? URL.createObjectURL(file) : null };
  $('share-file-heading').textContent = heading || (audio ? 'Save Shared Recording' : 'Save Shared File');
  $('share-file-name').textContent = recorded ? `Recorded ${recorded}` : `${file.name} · ${size(file.size)}`;
  $('share-file-modal').toggleAttribute('data-unsaved', !!recorded);  // Back doesn't close it
  $('share-file-player').hidden = !recorded;
  if (recorded) $('share-file-player').src = pending.playing;
  $('share-file-cancel').textContent = recorded ? 'Discard' : 'Cancel';
  $('share-file-hint').textContent = '';  // draw() writes a recording's
  document.querySelector(`input[name="${PREFIX}-mode"][value="new"]`).checked = true;
  $(`${PREFIX}-attach-section`).style.display = 'none';
  attachPickerReset(PREFIX);
  $('share-file-mode-section').hidden = !!under;
  $('share-file-under').hidden = !under;
  $('share-file-under-title').textContent = under ? under.title : '';
  $('share-file-keep-section').style.display = audio ? '' : 'none';
  $('share-file-keep').checked = true;  // a deleted recording can't be got back
  $('share-file-model-section').style.display = audio ? '' : 'none';
  if (audio) loadModels(pending);
  draw();
  $('share-file-modal').classList.add('open');
}

// The server's models by name, always starting on its default: a choice made for one
// recording is not carried to the next. Until they are here, or if they can't be had,
// the one choice is that default.
async function loadModels(share) {
  const select = $('share-file-model');
  select.replaceChildren(new Option('Loading models…', ''));
  try {
    const { default: usual, models } = await api('/api/voice/models');
    if (pending !== share) return;
    select.replaceChildren(...models.map(m => new Option(m, m, m === usual, m === usual)));
  } catch {
    if (pending === share) select.replaceChildren(new Option("The server's default (list not loaded)", ''));
  }
}

export const transcribingWith = model => `Transcribing with ${model || "the server's default"}… A long recording can take minutes.`;

// Why a transcription failed. With no answer from the server, it may still finish and
// save it, so trying again could save it twice. `where` is where it would then be:
// the Notes tab does not list what is saved under an item.
export function transcribeFailure(e, where) {
  return /^\d+: /.test(e.message || '')
    ? `Transcription failed: ${errorReason(e)}`
    : `Lost the connection. The recording may still be saved: look ${where} before trying again.`;
}

function draw() {
  const btn = $('share-file-save');
  btn.disabled = saving;
  btn.textContent = !saving ? 'Save' : pending && pending.audio ? 'Transcribing…' : 'Saving…';
  $('share-file-cancel').disabled = saving;
  $('share-file-keep').disabled = saving;
  $('share-file-model').disabled = saving;
  if (pending && pending.audio) {
    $('share-file-hint').textContent = saving
      ? transcribingWith($('share-file-model').value)
      : 'It is transcribed when you save it.';
  }
  $('share-file-keep-hint').textContent = $('share-file-keep').checked
    ? 'Play it from its item. The transcript is a note under it.'
    : 'The recording is deleted once it is transcribed.';
}

// The player keeps the audio it was given until it is told to let go
function stopPlaying() {
  if (!pending || !pending.playing) return;
  $('share-file-player').removeAttribute('src');
  $('share-file-player').load();
  URL.revokeObjectURL(pending.playing);
}

function close() {
  if (saving) return;  // the file is on its way
  $('share-file-modal').classList.remove('open');
  $('share-file-modal').removeAttribute('data-unsaved');
  attachPickerReset(PREFIX);
  stopPlaying();
  pending = null;
}

async function save() {
  if (saving || !pending) return;
  const mode = document.querySelector(`input[name="${PREFIX}-mode"]:checked`).value;
  const share = pending;
  const { file, audio, saveNew, saved, under } = share;
  const keep = audio && $('share-file-keep').checked;
  const model = audio ? $('share-file-model').value : '';
  if (!under && mode === 'new') {
    const recorded = !!share.playing;
    close();
    // The browser goes on asking before you leave until a recording just made is saved
    $('share-file-modal').toggleAttribute('data-unsaved', recorded);
    if (await saveNew(file, { keep, model }) && recorded) $('share-file-modal').removeAttribute('data-unsaved');
    return;
  }
  const parentId = under ? under.id : attachPickerGetId(PREFIX);
  if (!parentId) { showToast('Select an item to attach to', 'error'); return; }

  const form = new FormData();
  form.append('file', file);
  form.append('parent_id', String(parentId));
  if (audio) {
    form.append('title', file.name.replace(/\.[^.]+$/, ''));
    form.append('keep_recording', String(keep));
    if (model) form.append('model', model);
  }
  saving = true;
  draw();
  let done = null;
  let res = null;
  try {
    if (audio) {
      res = await api('/api/voice/transcribe', { method: 'POST', body: form });
      done = res.parent_id === parentId
        ? `Transcribed and attached: ${res.title}`
        : `The item was deleted meanwhile: saved ${res.title} as a new note`;
    } else {
      res = await api('/api/import', { method: 'POST', body: form });
      // A file the server could read nothing from comes back 200 with no item
      if (!res.item_id) throw new Error((res.errors || []).join('; ') || 'nothing found in it');
      done = res.items_held ? 'Already in LeStash, left where it is' : `Attached ${file.name}`;
    }
  } catch (e) {
    showToast(audio ? transcribeFailure(e, under ? `under ${under.title}` : 'under the item you picked') : `Save failed: ${errorReason(e)}`, 'error');
  } finally {
    saving = false;
    draw();
  }
  if (done === null) return;  // it stays open, to try again or pick another item
  if (pending === share) close();  // else the box now holds another, such as a recording just made
  showToast(done, 'ok');
  if (saved) saved(res);
}

function wire() {
  if (wired) return;
  wired = true;
  $('share-file-cancel').addEventListener('click', close);
  $('share-file-save').addEventListener('click', save);
  $('share-file-keep').addEventListener('change', draw);
  // Leaving LeStash, or reloading it, would lose a recording just made: the browser asks first
  window.addEventListener('beforeunload', e => {
    if (document.querySelector('#share-file-modal[data-unsaved]')) e.preventDefault();
  });
}
