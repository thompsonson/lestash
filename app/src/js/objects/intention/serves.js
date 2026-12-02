// "Serves" on an item's or a collection's page (#450): the intentions it serves, with
// a Landmark badge where an item is one, and a way to add one. The other end of the
// link the intention's page shows. See docs/ux-object-model-design.md, ORCA round 4.

import { api } from '../../api.js';
import { escHtml } from '../../util.js';
import { STATE_WORDS } from './card.js';

const json = body => ({ method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

// kind: 'item' or 'collection'
export function servesSectionHtml(kind, id) {
  return `<div class="item-view-children" id="serves-section" data-kind="${kind}" data-id="${id}" style="margin-top:1rem">
    <div class="item-view-children-title">Serves</div>
    <div id="serves-list"><span class="muted" style="font-size:0.8rem">Loading...</span></div>
    <div class="filters"><select id="serves-add" aria-label="Serve an intention"><option value="">+ Serve an intention…</option></select></div>
  </div>`;
}

export async function loadServes(kind, id, toast) {
  const section = document.getElementById('serves-section');
  if (!section || section.dataset.kind !== kind || section.dataset.id !== String(id)) return;
  const list = section.querySelector('#serves-list');
  const add = section.querySelector('#serves-add');
  const param = `${kind}_id`;
  let all, serving;
  try {
    [all, serving] = await Promise.all([
      api('/api/intentions'),
      api(`/api/intentions?${param}=${id}`),
    ]);
  } catch (e) {
    list.innerHTML = `<span class="muted">Could not load intentions: ${escHtml(e.message)}</span>`;
    return;
  }
  if (!document.body.contains(section)) return;
  const reload = () => loadServes(kind, id, toast);
  const linkOf = o => o.links.find(l => l[param] === Number(id));

  // One card per intention, as the rows on its own page: its state and Landmark badge
  // inside, ★/☆ and ✕ beside it (#451, D2)
  list.className = serving.length ? 'item-list' : '';
  list.innerHTML = serving.length ? serving.map(o => {
    const landmark = kind === 'item' && !!(linkOf(o) && linkOf(o).landmark);
    const lmTitle = landmark ? 'Landmark: tap to make it a plain link' : 'Make it a landmark';
    const star = kind === 'item'
      ? `<button type="button" data-landmark="${o.id}" aria-pressed="${landmark}" title="${lmTitle}" aria-label="${lmTitle}">${landmark ? '★' : '☆'}</button>`
      : '';
    const rmTitle = 'Remove: it no longer serves this intention';
    return `<div class="collection-item intention-link serves-row">
      <a class="item-card" href="/intentions/${o.id}">
        <div class="item-card-header"><span class="kind-icon" aria-hidden="true">◎</span> <span class="item-title">${escHtml(o.statement)}</span></div>
        <div class="item-footer"><span>Intention</span>
          ${o.state !== 'active' ? `<span class="intention-tag intention-state-${o.state}">${STATE_WORDS[o.state]}</span>` : ''}
          ${landmark ? '<span class="intention-tag landmark-badge">★ Landmark</span>' : ''}</div>
      </a>
      <div class="collection-moves">${star}<button type="button" data-remove="${o.id}" title="${rmTitle}" aria-label="${rmTitle}">✕</button></div>
    </div>`;
  }).join('') : '<span class="muted" style="font-size:0.8rem">No intention yet.</span>';

  const servingIds = new Set(serving.map(o => o.id));
  add.innerHTML = '<option value="">+ Serve an intention…</option>' + all
    .filter(o => !servingIds.has(o.id))
    .map(o => `<option value="${o.id}">${escHtml(o.statement)}</option>`).join('');
  add.hidden = add.options.length < 2;

  const change = async (path, init, done) => {
    try {
      await api(path, init);
      toast(done, 'ok');
      reload();
    } catch (err) {
      toast('Failed: ' + err.message, 'error');
    }
  };
  add.onchange = () => {
    if (add.value) change(`/api/intentions/${add.value}/links`, json({ [param]: Number(id) }), 'Now serves it');
  };
  list.onclick = e => {
    const lm = e.target.closest('[data-landmark]');
    if (lm) {
      const on = lm.getAttribute('aria-pressed') !== 'true';
      change(`/api/intentions/${lm.dataset.landmark}/links`, json({ item_id: Number(id), landmark: on }),
        on ? 'Now a landmark' : 'No longer a landmark');
      return;
    }
    const rm = e.target.closest('[data-remove]');
    if (rm) change(`/api/intentions/${rm.dataset.remove}/links?${param}=${id}`, { method: 'DELETE' }, 'Removed');
  };
}
