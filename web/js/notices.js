/* The short list of things asking for you.

   Not a feed and not a nudge. Every entry is something already true in the
   database, with the screen that fixes it one click away — a notice you cannot
   act on is an interruption, and one the tool invented is worse than silence.

   Refreshed when a screen changes, because that is when the underlying numbers
   can have changed. Nothing polls. */

import { api, el, esc } from './core.js';
import { click } from './actions.js';

let open = false;
let cache = { notices: [], count: 0, worst: '' };

export async function refreshNotices() {
  cache = await api('/api/notices').catch(() => ({ notices: [], count: 0, worst: '' }));
  const dot = el('#notices-dot');
  const btn = el('#notices-btn');
  if (!dot || !btn) return;
  dot.hidden = !cache.count;
  dot.className = 'dot ' + (cache.worst || '');
  btn.title = cache.count
    ? `${cache.count} thing(s) asking for you`
    : 'Nothing is asking for you';
  if (open) render();
}

function render() {
  const panel = el('#notices-panel');
  panel.innerHTML = cache.count ? `
    <ul>${cache.notices.map((n) => `
      <li class="notice notice-${esc(n.severity)}">
        <button data-notice="${esc(n.view)}">
          <b>${esc(n.title)}</b>
          <span class="meta">${esc(n.detail)}</span>
        </button>
      </li>`).join('')}</ul>`
    : `<p class="empty">Nothing is asking for you. Overdue work, firms gone
       quiet, blank materials and flagged imports would all show up here.</p>`;
}

export function initNotices(show) {
  const btn = el('#notices-btn');
  const panel = el('#notices-panel');
  if (!btn || !panel) return;

  const setOpen = (on) => {
    open = on;
    panel.hidden = !on;
    btn.setAttribute('aria-expanded', String(on));
    if (on) render();
  };

  btn.addEventListener('click', (e) => { e.stopPropagation(); setOpen(!open); });
  // Click away and Escape both close it. A panel you can only dismiss by
  // finding the same small button again is a panel people leave open.
  document.addEventListener('click', (e) => {
    if (open && !panel.contains(e.target)) setOpen(false);
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && open) setOpen(false); });

  click.notice = async (view) => { setOpen(false); await show(view); };
}
