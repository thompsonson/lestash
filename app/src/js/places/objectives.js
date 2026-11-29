// Objectives (#450): the list at /objectives and each objective's page. The list puts
// active objectives first, then faded, reached and discarded, which collapse; each is
// most recently changed first. A new objective starts here.

import { api } from '../api.js';
import { navigate, route } from '../router.js';
import { escHtml } from '../util.js';
import { renderObjectiveCard, STATES, STATE_WORDS } from '../objects/objective/card.js';
import { drawObjective } from '../objects/objective/page.js';

async function drawList(toast) {
  const tab = document.getElementById('tab-objectives');
  tab.innerHTML = `
    <h2 class="help-title">Objectives</h2>
    <p class="muted">What your work is for, and the items and collections that serve it.</p>
    <form class="objective-new filters" id="objective-new">
      <input name="statement" placeholder="A new objective, in your words" aria-label="A new objective, in your words" required>
      <button type="submit">Add</button>
    </form>
    <div id="objective-lists"><div class="empty-state"><div class="spinner"></div></div></div>`;
  tab.querySelector('#objective-new').addEventListener('submit', async e => {
    e.preventDefault();
    const input = e.target.statement;
    try {
      const o = await api('/api/objectives', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ statement: input.value }),
      });
      input.value = '';
      toast('Objective added', 'ok');
      navigate(`/objectives/${o.id}`);
    } catch (err) {
      toast('Failed: ' + err.message, 'error');
    }
  });
  const box = tab.querySelector('#objective-lists');
  let all;
  try {
    all = await api('/api/objectives');
  } catch (e) {
    box.innerHTML = `<div class="empty-state">Could not load objectives: ${escHtml(e.message)}</div>`;
    return { failed: true };
  }
  if (location.pathname !== '/objectives') return;
  box.innerHTML = all.length ? '' : '<div class="empty-state">No objectives yet. Add one above.</div>';
  for (const state of STATES) {
    const these = all.filter(o => o.state === state);
    if (!these.length) continue;
    const list = document.createElement('div');
    list.className = 'item-list';
    these.forEach(o => list.appendChild(renderObjectiveCard(o)));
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

// The address whose load failed, for reconnect to draw again; null when none did
let failedAt = null;
export const failedObjectivesPath = () => failedAt;

async function drawn(path, draw) {
  const result = await draw();
  if (location.pathname === path) failedAt = result && result.failed ? path : null;
}

export function startObjectives(show, toast) {
  route(/^\/objectives$/, () => {
    show('tab-objectives', 'objectives');
    return drawn('/objectives', () => drawList(toast));
  });
  route(/^\/objectives\/(\d+)$/, ([, id]) => {
    show('item-view', 'objectives');
    const container = document.getElementById('item-view-content');
    return drawn(`/objectives/${id}`, () => drawObjective(id, container, { toast }));
  });
}
