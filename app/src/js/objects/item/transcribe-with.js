// "Transcribe with", under a kept recording's player (#506): one more transcript of it,
// from a model picked here, as a note under it. One transcript for each model.
import { api } from '../../api.js';
import { showToast } from '../../toast.js';
import { forgetItem } from '../../router.js';
import { errorReason } from './add-files.js';
import { transcribingWith } from './share-file.js';

// The recordings being transcribed from this page, and the model at work on each: the
// page may be left, or drawn again, before it is done
const working = new Map();

const hasRecording = item => item.source_type === 'voice'
  && (item.media || []).some(m => m.media_type === 'audio' && m.available && !m.superseded_at);

export function transcribeWithHtml(item) {
  if (!hasRecording(item)) return '';
  return `<div class="transcribe-with" data-item-id="${item.id}">
    <label for="transcribe-with-model">Transcribe with</label>
    <div class="transcribe-with-row">
      <select id="transcribe-with-model" disabled><option value="">Loading models…</option></select>
      <button type="button" class="sync-btn" disabled>Transcribe</button>
    </div>
    <span class="transcribe-with-hint" role="status"></span>
  </div>`;
}

// `added(note, item)` shows the new transcript among the parts, if the item is still shown
export function wireTranscribeWith(container, item, added) {
  const box = container.querySelector('.transcribe-with');
  if (!box) return;
  box.querySelector('button').addEventListener('click', () => transcribe(item, added));
  draw(item.id);
}

// The list as it is now: it opens on the first model with no transcript here yet
async function draw(id) {
  const box = document.querySelector(`.transcribe-with[data-item-id="${id}"]`);
  if (!box) return;
  const select = box.querySelector('select');
  const button = box.querySelector('button');
  const hint = box.querySelector('.transcribe-with-hint');
  const model = working.get(id);
  select.disabled = button.disabled = true;
  button.textContent = model ? 'Transcribing…' : 'Transcribe';
  if (model) {
    select.replaceChildren(new Option(model, model));
    hint.textContent = transcribingWith(model);
    return;
  }
  let models, used;
  try {
    ({ models, used } = await api(`/api/voice/models?recording_id=${id}`));
  } catch {
    hint.textContent = 'Could not load the models. Open this page again to try.';
    return;
  }
  if (working.has(id)) return;
  select.replaceChildren(...models.map(m => {
    const option = new Option(used.includes(m) ? `${m} (done)` : m, m);
    option.disabled = used.includes(m);
    return option;
  }));
  const next = models.find(m => !used.includes(m));
  select.value = next || models[0];
  select.disabled = button.disabled = !next;
  hint.textContent = next
    ? 'Adds the transcript as a note under this recording.'
    : 'This recording has a transcript from every model.';
}

async function transcribe(item, added) {
  const model = document.getElementById('transcribe-with-model').value;
  if (!model || working.has(item.id)) return;
  working.set(item.id, model);
  draw(item.id);
  let done = null;
  try {
    done = await api(`/api/voice/recordings/${item.id}/transcripts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model }),
    });
    showToast(`Transcribed: ${done.title}`, 'ok');
  } catch (e) {
    forgetItem(item.id);
    // With no answer from the server, it may still finish and save it
    showToast(/^\d+: /.test(e.message || '')
      ? `Not transcribed: ${errorReason(e)}`
      : 'Lost the connection. The transcript may still be saved: open the recording again in a few minutes.', 'error');
  } finally {
    working.delete(item.id);
    draw(item.id);
  }
  if (!done) return;
  try {
    added(await api(`/api/items/${done.transcript_id}`), item);
  } catch {
    forgetItem(item.id);
    showToast('The transcript is saved. Open the recording again to see it.', 'error');
  }
}
