// An intention's card (#450): its statement, its state, and what serves it.
// Cards are links to /intentions/<id>. See docs/ux-object-model-design.md, ORCA round 4.

import { escHtml, relTime } from '../../util.js';

export const STATES = ['active', 'faded', 'realised', 'discarded'];
export const STATE_WORDS = { active: 'Active', faded: 'Faded', realised: 'Realised', discarded: 'Discarded' };

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

// SQLite writes UTC without a zone; read it as UTC
export function utc(text) {
  return text && !/[zZ]|[+-]\d\d:?\d\d$/.test(text) ? text.replace(' ', 'T') + 'Z' : text;
}

export function servingLine(links) {
  const landmarks = links.filter(l => l.landmark).length;
  const items = links.filter(l => l.item_id !== null && !l.landmark).length;
  const collections = links.filter(l => l.collection_id !== null).length;
  const parts = [];
  if (landmarks) parts.push(plural(landmarks, 'landmark', 'landmarks'));
  if (items) parts.push(plural(items, 'item', 'items'));
  if (collections) parts.push(plural(collections, 'collection', 'collections'));
  return parts.join(' · ') || 'Nothing serves it yet';
}

export function renderIntentionCard(o) {
  const card = document.createElement('a');
  card.className = 'item-card intention-card';
  card.href = `/intentions/${o.id}`;
  card.innerHTML = `
    <div class="item-card-header">
      <span class="item-title">${escHtml(o.statement)}</span>
      <span class="item-date">${relTime(utc(o.updated_at))}</span>
    </div>
    <div class="item-footer">
      <span class="intention-tag intention-state-${o.state}">${STATE_WORDS[o.state] || escHtml(o.state)}</span>
      <span>${escHtml(servingLine(o.links))}</span>
    </div>`;
  return card;
}
