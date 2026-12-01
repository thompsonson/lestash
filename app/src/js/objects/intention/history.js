// An intention's history (#450), read as changes, not records. Each saved record is
// the intention as it was before a change; comparing it with the next one says what
// changed: "Revised (version 2 → 3)", "Linked Paper as a landmark", "Faded".

import { escHtml, dateText } from '../../util.js';
import { STATE_WORDS, utc } from './card.js';

// The reasons core/intentions.py saves when you give none
const DEFAULT_REASONS = new Set([
  'revised', 'linked', 'linked as a landmark', 'made a landmark', 'landmark removed', 'unlinked',
]);
const isDefault = r => DEFAULT_REASONS.has(r) || r.startsWith('state: ') || r.startsWith('merge:');

const key = l => (l.item_id != null ? `item:${l.item_id}` : `collection:${l.collection_id}`);

function linkMap(links) {
  return new Map(links.map(l => [key(l), l]));
}

// What changed from `before` (a saved record) to `after` (the next record, or now)
export function changesBetween(before, after, nameOf) {
  const lines = [];
  if (before.version !== after.version) {
    lines.push(`Revised (version ${before.version} → ${after.version})`);
  }
  if (before.state !== after.state) lines.push(STATE_WORDS[after.state] || after.state);
  const was = linkMap(before.links);
  const now = linkMap(after.links);
  for (const [k, l] of now) {
    const old = was.get(k);
    if (!old) lines.push(`Linked ${nameOf(k)}${l.landmark ? ' as a landmark' : ''}`);
    else if (!old.landmark && l.landmark) lines.push(`Made ${nameOf(k)} a landmark`);
    else if (old.landmark && !l.landmark) lines.push(`${nameOf(k)}: no longer a landmark`);
  }
  for (const k of was.keys()) if (!now.has(k)) lines.push(`Unlinked ${nameOf(k)}`);
  return lines;
}

// `history` newest first; `current` the intention now. Names come from its links today;
// a thing no longer linked is named by its kind and id.
export function historyHtml(history, current) {
  if (!history.length) return '<div class="muted">No changes yet.</div>';
  const names = new Map(current.links.map(l => [key(l), l.title]));
  const nameOf = k => {
    const title = names.get(k);
    const [kind, id] = k.split(':');
    return title ? `“${title}”` : `${kind} ${id}`;
  };
  const records = [
    { version: current.version, state: current.state, links: current.links },
    ...history,
  ];
  const rows = history.map((h, i) => {
    const after = records[i];  // the record after this change: the one newer than it
    let lines = changesBetween(h, after, nameOf);
    // A merge reads by its reason: the links it moved belong to it
    if (h.reason && h.reason.startsWith('merge:')) lines = [`Merge: ${h.reason.slice(6).trim()}`];
    const text = lines.length ? lines.map(escHtml).join('; ') : escHtml(h.reason || 'Changed');
    // Your own reason, not the one LeStash gives a change by default
    const reason = h.reason && lines.length && !isDefault(h.reason) ? `<span class="muted"> · ${escHtml(h.reason)}</span>` : '';
    return `<li class="intention-change">
      <details>
        <summary>${text}${reason} <span class="muted">· ${escHtml(dateText(utc(h.changed_at)))}</span></summary>
        <div class="intention-record muted">Before: “${escHtml(h.statement)}”, version ${h.version},
          ${escHtml(STATE_WORDS[h.state] || h.state)}, ${h.links.length} linked</div>
      </details>
    </li>`;
  });
  return `<ul class="intention-history">${rows.join('')}</ul>`;
}
