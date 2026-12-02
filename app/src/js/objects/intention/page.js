// An intention's page (#450): its statement and version, one control for its state,
// then what serves it: landmarks first, then items by kind, then collections; its
// history last, collapsed. There is no Delete: intentions are never deleted.
// See docs/ux-object-model-design.md, ORCA round 4.

import { api } from '../../api.js';
import { escHtml } from '../../util.js';
import { renderCard } from '../item/card.js';
import { attachPickerReset, attachPickerSuggest, attachPickerGetId } from '../item/picker.js';
import { STATES, STATE_WORDS } from './card.js';
import { historyHtml } from './history.js';

const PAGE = 100;

// Every item that serves it, a page of the API at a time, so none is out of reach
async function allItems(id, landmark) {
  const items = [];
  let total = 0;
  do {
    const data = await api(`/api/items?intention=${id}&landmark=${landmark}&limit=${PAGE}&offset=${items.length}`);
    total = data.total;
    items.push(...data.items);
    if (!data.items.length) break;
  } while (items.length < total);
  return { items, total };
}
const json = body => ({ method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

function stateControl(o) {
  const buttons = STATES.map(s => {
    const on = s === o.state;
    return `<button type="button" class="chip${on ? ' on' : ''}" data-state="${s}" aria-pressed="${on}">${STATE_WORDS[s]}</button>`;
  }).join('');
  return `<div class="chips intention-states" role="group" aria-label="State">${buttons}</div>`;
}

// One row: the thing's card, then its role and a way to remove it
function row(card, { landmark, onLandmark, onRemove }) {
  const li = document.createElement('div');
  li.className = 'collection-item intention-link';
  li.appendChild(card);
  const actions = document.createElement('div');
  actions.className = 'collection-moves';
  if (onLandmark) {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = landmark ? '★' : '☆';
    b.title = landmark ? 'Landmark: tap to make it a plain link' : 'Make it a landmark';
    b.setAttribute('aria-pressed', String(landmark));
    b.setAttribute('aria-label', b.title);
    b.addEventListener('click', onLandmark);
    actions.appendChild(b);
  }
  const x = document.createElement('button');
  x.type = 'button';
  x.textContent = '✕';
  x.title = 'Remove: it no longer serves this intention';
  x.setAttribute('aria-label', x.title);
  x.addEventListener('click', onRemove);
  actions.appendChild(x);
  li.appendChild(actions);
  return li;
}

function collectionCard(link) {
  const a = document.createElement('a');
  a.className = 'item-card';
  a.href = `/collections/${link.collection_id}`;
  a.innerHTML = `<div class="item-card-header"><span class="item-title">${escHtml(link.title || `Collection ${link.collection_id}`)}</span></div>
    <div class="item-footer"><span>Collection</span></div>`;
  return a;
}

// The latest draw: an earlier one that finishes after it is dropped
let drawing = 0;

// `redraw`: after a change, the old page stays until the new one is ready, so the
// scroll position is kept. Design choice (D1, 2 Dec 2026): a redraw rebuilds the page
// from the server, so a half-done edit elsewhere on it (an open Revise, the item
// search) is dropped. The page holds no screen state beyond History's open state;
// keeping edits would need more, as the collection page also does without.
export async function drawIntention(id, container, { toast, redraw = false }) {
  const here = `/intentions/${id}`;
  // A redraw after a change may come once you've gone elsewhere: leave that page be
  if (location.pathname !== here) return;
  const mine = ++drawing;
  if (!redraw) container.innerHTML = '<div class="empty-state"><div class="spinner"></div></div>';
  let o, landmarks, items, history;
  try {
    [o, landmarks, items, history] = await Promise.all([
      api(`/api/intentions/${id}`),
      allItems(id, true),
      allItems(id, false),
      api(`/api/intentions/${id}/history`),
    ]);
  } catch (e) {
    if (mine !== drawing) return;
    if (redraw) { toast('Could not reload: ' + e.message, 'error'); return; }
    if (location.pathname === here) {
      container.innerHTML = `<div class="empty-state" style="padding:2rem">Could not load this intention: ${escHtml(e.message)}</div>`;
    }
    return;
  }
  if (mine !== drawing || location.pathname !== here) return;
  const again = () => drawIntention(id, container, { toast, redraw: true });
  const change = async (path, init, done) => {
    try {
      await api(path, init);
      if (done) toast(done, 'ok');
      await again();
    } catch (err) {
      toast('Failed: ' + err.message, 'error');
    }
  };

  const collections = o.links.filter(l => l.collection_id !== null);
  const historyOpen = redraw && !!container.querySelector('.intention-history-section[open]');
  container.innerHTML = `
    <div class="item-view-title"><span class="kind-icon" aria-hidden="true">◎</span> <span id="intention-statement">${escHtml(o.statement)}</span></div>
    <div class="item-view-meta">Intention · version ${o.version}
      <button type="button" class="link-btn" id="intention-revise">Revise</button></div>
    <form class="intention-revise-form" id="intention-revise-form" hidden>
      <textarea name="statement" rows="3" aria-label="The intention, in your words">${escHtml(o.statement)}</textarea>
      <div class="copy-form-actions">
        <button class="sync-btn" type="submit">Save as version ${o.version + 1}</button>
        <button class="sync-btn" type="button" id="intention-revise-cancel">Cancel</button>
      </div>
    </form>
    ${stateControl(o)}
    <div class="item-view-children">
      <div class="item-view-children-title">Landmarks <span class="muted">· ${landmarks.total}</span></div>
      <div class="item-list" id="intention-landmarks"></div>
    </div>
    <div class="item-view-children" id="intention-items"></div>
    <div class="item-view-children">
      <div class="item-view-children-title">Collections <span class="muted">· ${collections.length}</span></div>
      <div class="item-list" id="intention-collections"></div>
      <div class="filters"><select id="intention-add-collection" aria-label="Add a collection that serves it"><option value="">+ Add a collection…</option></select></div>
    </div>
    <div class="item-view-children">
      <div class="item-view-children-title">Add an item</div>
      <div class="filters intention-search"><input type="text" id="intention-add-search" placeholder="Search items…" aria-label="Search items to add" oninput="attachPickerSearch('intention-add', this.value)"></div>
      <div id="intention-add-results" class="intention-picker-results" style="display:none"></div>
      <div id="intention-add-selected" class="intention-picker-selected" style="display:none"></div>
      <div class="copy-form-actions">
        <button class="sync-btn" type="button" id="intention-add-item">Add</button>
        <button class="sync-btn" type="button" id="intention-add-landmark">Add as a landmark</button>
      </div>
    </div>
    <details class="item-view-children intention-history-section"${historyOpen ? ' open' : ''}>
      <summary class="item-view-children-title">History <span class="muted">· ${history.length} ${history.length === 1 ? 'change' : 'changes'}</span></summary>
      ${historyHtml(history, o)}
    </details>`;

  // Revise: a new version, the old one kept in history
  const form = container.querySelector('#intention-revise-form');
  container.querySelector('#intention-revise').addEventListener('click', () => { form.hidden = false; form.statement.focus(); });
  container.querySelector('#intention-revise-cancel').addEventListener('click', () => { form.hidden = true; });
  form.addEventListener('submit', e => {
    e.preventDefault();
    // The same words make no new version (core.revise), so nothing is said to change
    if (form.statement.value.trim() === o.statement) { form.hidden = true; toast('No change', 'ok'); return; }
    change(`/api/intentions/${id}`, { ...json({ statement: form.statement.value }), method: 'PATCH' }, 'Revised');
  });

  // State: any to any, at once; history keeps the old one, so nothing asks first
  container.querySelector('.intention-states').addEventListener('click', e => {
    const b = e.target.closest('button[data-state]');
    if (!b || b.dataset.state === o.state) return;
    change(`/api/intentions/${id}`, { ...json({ state: b.dataset.state }), method: 'PATCH' }, STATE_WORDS[b.dataset.state]);
  });

  const setLink = (body, done) => change(`/api/intentions/${id}/links`, json(body), done);
  const removeLink = (param, done) => change(`/api/intentions/${id}/links?${param}`, { method: 'DELETE' }, done);
  const itemRow = (item, landmark) => row(renderCard(item), {
    landmark,
    onLandmark: () => setLink({ item_id: item.id, landmark: !landmark }, landmark ? 'No longer a landmark' : 'Now a landmark'),
    onRemove: () => removeLink(`item_id=${item.id}`, 'Removed'),
  });

  const lmList = container.querySelector('#intention-landmarks');
  landmarks.items.forEach(item => lmList.appendChild(itemRow(item, true)));
  if (!landmarks.total) lmList.innerHTML = '<div class="muted">No landmarks yet. Mark an item ☆ below, or from its page.</div>';

  // Items by kind, in the order of their first appearance
  const byKind = new Map();
  for (const item of items.items) {
    const k = item.kind_label || item.kind || 'Item';
    if (!byKind.has(k)) byKind.set(k, []);
    byKind.get(k).push(item);
  }
  const itemsBox = container.querySelector('#intention-items');
  itemsBox.innerHTML = `<div class="item-view-children-title">Items <span class="muted">· ${items.total}</span></div>`;
  if (!items.total) itemsBox.insertAdjacentHTML('beforeend', '<div class="muted">No other items yet.</div>');
  for (const [kind, list] of byKind) {
    itemsBox.insertAdjacentHTML('beforeend', `<div class="intention-kind muted">${escHtml(kind)} · ${list.length}</div>`);
    const box = document.createElement('div');
    box.className = 'item-list';
    list.forEach(item => box.appendChild(itemRow(item, false)));
    itemsBox.appendChild(box);
  }

  const collList = container.querySelector('#intention-collections');
  collections.forEach(link => collList.appendChild(row(collectionCard(link), {
    onRemove: () => removeLink(`collection_id=${link.collection_id}`, 'Removed'),
  })));
  if (!collections.length) collList.innerHTML = '<div class="muted">No collections yet.</div>';
  const pick = container.querySelector('#intention-add-collection');
  api('/api/collections').then(all => {
    const linked = new Set(collections.map(l => l.collection_id));
    pick.insertAdjacentHTML('beforeend', all.filter(c => !linked.has(c.id))
      .map(c => `<option value="${c.id}">${escHtml(c.name)} (${c.item_count})</option>`).join(''));
  }).catch(() => {});
  pick.addEventListener('change', () => {
    if (pick.value) setLink({ collection_id: Number(pick.value) }, 'Collection added');
  });

  // Add an item: the picker the share dialogs use
  attachPickerReset('intention-add');
  container.querySelector('#intention-add-search').addEventListener('focus', () => attachPickerSuggest('intention-add'), { once: true });
  // Add leaves a landmark one already linked as it is; Add as a landmark makes it one
  for (const [btn, landmark] of [['#intention-add-item', null], ['#intention-add-landmark', true]]) {
    container.querySelector(btn).addEventListener('click', () => {
      const itemId = attachPickerGetId('intention-add');
      if (!itemId) { toast('Pick an item first', 'error'); return; }
      const body = landmark ? { item_id: itemId, landmark } : { item_id: itemId };
      setLink(body, landmark ? 'Added as a landmark' : 'Added');
    });
  }
}
