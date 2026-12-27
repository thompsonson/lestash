// A recording, PDF, text or Markdown file shared from another app (#114). It is saved
// as a new item, as before, or put under an existing item picked here. A recording
// is transcribed when it is saved; kept, it is an item with its audio, and the
// transcript is a note under it (#506).
import { api } from '../../api.js';
import { showToast } from '../../toast.js';
import { errorReason } from './add-files.js';
import { attachPickerGetId, attachPickerReset } from './picker.js';

const PREFIX = 'share-file';

let pending = null;  // { file, audio, saveNew, saved }
let saving = false;
let wired = false;

const $ = id => document.getElementById(id);

const size = n => n < 1048576 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1048576).toFixed(1)} MB`;

// `saveNew(file, { keep })` saves it as a new item, the way a share did before, keeping
// a recording's audio if `keep`; `saved()` runs
// once it is saved under an item.
//
// One share at a time, by design: a newer share replaces the one open, as the text and
// image share dialogs do, even while that one saves. What a share arriving meanwhile
// should do is undecided and out of scope for #114; it is #436, under the model gate.
export function openShareFile(file, { audio = false, saveNew, saved }) {
  wire();
  pending = { file, audio, saveNew, saved };
  $('share-file-heading').textContent = audio ? 'Save Shared Recording' : 'Save Shared File';
  $('share-file-name').textContent = `${file.name} · ${size(file.size)}`;
  $('share-file-hint').textContent = audio ? 'It is transcribed when you save it.' : '';
  document.querySelector(`input[name="${PREFIX}-mode"][value="new"]`).checked = true;
  $(`${PREFIX}-attach-section`).style.display = 'none';
  attachPickerReset(PREFIX);
  $('share-file-keep-section').style.display = audio ? '' : 'none';
  $('share-file-keep').checked = true;  // a deleted recording can't be got back
  draw();
  $('share-file-modal').classList.add('open');
}

function draw() {
  const btn = $('share-file-save');
  btn.disabled = saving;
  btn.textContent = !saving ? 'Save' : pending && pending.audio ? 'Transcribing…' : 'Saving…';
  $('share-file-cancel').disabled = saving;
  $('share-file-keep').disabled = saving;
  $('share-file-keep-hint').textContent = $('share-file-keep').checked
    ? 'Play it from its item. The transcript is a note under it.'
    : 'The recording is deleted once it is transcribed.';
}

function close() {
  if (saving) return;  // the file is on its way
  $('share-file-modal').classList.remove('open');
  attachPickerReset(PREFIX);
  pending = null;
}

async function save() {
  if (saving || !pending) return;
  const mode = document.querySelector(`input[name="${PREFIX}-mode"]:checked`).value;
  const { file, audio, saveNew, saved } = pending;
  const keep = audio && $('share-file-keep').checked;
  if (mode === 'new') {
    close();
    saveNew(file, { keep });
    return;
  }
  const parentId = attachPickerGetId(PREFIX);
  if (!parentId) { showToast('Select an item to attach to', 'error'); return; }

  const form = new FormData();
  form.append('file', file);
  form.append('parent_id', String(parentId));
  if (audio) {
    form.append('title', file.name.replace(/\.[^.]+$/, ''));
    form.append('keep_recording', String(keep));
  }
  saving = true;
  draw();
  let done = null;
  try {
    if (audio) {
      const res = await api('/api/voice/transcribe', { method: 'POST', body: form });
      done = res.parent_id === parentId
        ? `Transcribed and attached: ${res.title}`
        : `The item was deleted meanwhile: saved ${res.title} as a new note`;
    } else {
      const res = await api('/api/import', { method: 'POST', body: form });
      // A file the server could read nothing from comes back 200 with no item
      if (!res.item_id) throw new Error((res.errors || []).join('; ') || 'nothing found in it');
      done = res.items_held ? 'Already in LeStash, left where it is' : `Attached ${file.name}`;
    }
  } catch (e) {
    showToast(`${audio ? 'Transcription' : 'Save'} failed: ${errorReason(e)}`, 'error');
  } finally {
    saving = false;
    draw();
  }
  if (done === null) return;  // it stays open, to try again or pick another item
  close();
  showToast(done, 'ok');
  if (saved) saved();
}

function wire() {
  if (wired) return;
  wired = true;
  $('share-file-cancel').addEventListener('click', close);
  $('share-file-save').addEventListener('click', save);
  $('share-file-keep').addEventListener('change', draw);
}
