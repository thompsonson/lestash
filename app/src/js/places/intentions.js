// Intentions (#450): the list at /intentions and each intention's page. The list puts
// active intentions first, then faded, realised and discarded, which collapse; each is
// most recently changed first. A new intention starts here.

import { api } from '../api.js';
import { navigate, route } from '../router.js';
import { escHtml } from '../util.js';
import { renderIntentionCard, STATES, STATE_WORDS } from '../objects/intention/card.js';
import { drawIntention } from '../objects/intention/page.js';

async function drawList(toast, draw) {
  const tab = document.getElementById('tab-intentions');
  tab.innerHTML = `
    <h2 class="help-title">Intentions</h2>
    <p class="muted">What your work is for, and the items and collections that serve it.</p>
    <form class="intention-new filters" id="intention-new">
      <input name="statement" placeholder="A new intention, in your words" aria-label="A new intention, in your words" required>
      <button type="submit">Add</button>
    </form>
    <div id="intention-lists"><div class="empty-state"><div class="spinner"></div></div></div>`;
  tab.querySelector('#intention-new').addEventListener('submit', async e => {
    e.preventDefault();
    const input = e.target.statement;
    try {
      const o = await api('/api/intentions', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ statement: input.value }),
      });
      input.value = '';
      toast('Intention added', 'ok');
      navigate(`/intentions/${o.id}`);
    } catch (err) {
      toast('Failed: ' + err.message, 'error');
    }
  });
  const box = tab.querySelector('#intention-lists');
  let all;
  try {
    all = await api('/api/intentions');
  } catch (e) {
    if (!draw.current()) return;
    box.innerHTML = `<div class="empty-state">Could not load intentions: ${escHtml(e.message)}</div>`;
    draw.failed();
    return;
  }
  if (!draw.current()) return;
  box.innerHTML = all.length ? '' : '<div class="empty-state">No intentions yet. Add one above.</div>';
  for (const state of STATES) {
    const these = all.filter(o => o.state === state);
    if (!these.length) continue;
    const list = document.createElement('div');
    list.className = 'item-list';
    these.forEach(o => list.appendChild(renderIntentionCard(o)));
    if (state === 'active') {
      box.appendChild(list);
      continue;
    }
    const group = document.createElement('details');
    group.className = 'item-view-children';
    group.innerHTML = `<summary class="item-view-children-title">${STATE_WORDS[state]} <span class="muted">· ${these.length}</span></summary>`;
    group.appendChild(list);
    box.appendChild(group);
  }
}

export function startIntentions(show, toast) {
  route(/^\/intentions$/, (m, url, draw) => {
    show('tab-intentions', 'intentions');
    return drawList(toast, draw);
  });
  route(/^\/intentions\/(\d+)$/, ([, id], url, draw) => {
    show('item-view', 'intentions');
    return drawIntention(id, document.getElementById('item-view-content'), { toast, draw });
  });
}
