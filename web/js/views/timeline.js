/* The history panel that opens under a company or a recruiter, and the one-line
   form that adds to it.

   Not a view of its own — it hangs off a row wherever rows are listed, the same
   way the draft panel hangs off a task. */

import { api, esc, setOpen, today, toast } from '../core.js';
import { click } from '../actions.js';

const CHANNELS = ['linkedin', 'email', 'phone', 'meeting', 'portal'];
const DIRECTIONS = [['out', 'I wrote / called'], ['in', 'They replied']];

// `system` rows are the app's own history, dimmed so they never read as contact
// you made. The API refuses to write one by hand, so this is display only.
const row = (i) => `
  <li class="log-item ${i.channel === 'system' ? 'system' : ''}">
    <span class="log-when">${esc(i.at)}</span>
    <span class="log-dir dir-${esc(i.direction)}">${i.direction === 'out' ? '→'
      : i.direction === 'in' ? '←' : '·'}</span>
    <span class="log-chan">${esc(i.channel)}</span>
    <span class="grow">${esc(i.body)}${i.contact_name
      ? ` <span class="meta">· ${esc(i.contact_name)}</span>` : ''}</span>
    ${i.channel === 'system' ? '' : `<button data-unlog="${i.id}" class="ghost">×</button>`}
  </li>`;

function form(scope, id) {
  return `
    <div class="log-form" data-log-form="${scope}:${id}">
      <input type="date" data-f="at" value="${today()}" max="${today()}">
      <select data-f="direction">${DIRECTIONS.map(([v, label]) =>
        `<option value="${v}">${label}</option>`).join('')}</select>
      <select data-f="channel">${CHANNELS.map((c) =>
        `<option value="${c}">${c}</option>`).join('')}</select>
      <input data-f="body" placeholder="What happened — one line" size="40">
      <button data-savelog="${scope}:${id}">Log it</button>
    </div>`;
}

/** Draw the panel for one company or one contact into `box`. */
export async function drawTimeline(box, scope, id) {
  const rows = await api(`/api/interactions?${scope}_id=${id}`);
  box.innerHTML = form(scope, id) + (rows.length
    ? `<ul class="log">${rows.map(row).join('')}</ul>`
    : '<p class="empty">Nothing logged yet. The app files its own entries here too.</p>');
}

/* ------------------------------------------------------------------ actions */

/** The panel belonging to THIS button, not the first one in the document.
 *
 *  Today and Companies can both list the same company, so
 *  `document.querySelector('[data-log-out="company:172"]')` returns whichever
 *  view happens to sit higher in index.html — and clicking History in one view
 *  silently filled the other view's hidden panel while nothing appeared to
 *  happen. Sections are the boundary; every panel lives inside one.
 */
const panelFor = (b, target) =>
  (b.closest('section') || document).querySelector(`[data-log-out="${target}"]`);

// data-log="company:12" — one handler for both kinds of row.
click.log = async (target, b) => {
  const [scope, id] = target.split(':');
  const box = panelFor(b, target);
  if (!box.hidden) { box.hidden = true; setOpen(b, 'History', false); return; }
  await drawTimeline(box, scope, id);
  box.hidden = false;
  setOpen(b, 'History', true);
};

click.savelog = async (target, b) => {
  const [scope, id] = target.split(':');
  const wrap = b.closest('.log-form');
  const val = (f) => wrap.querySelector(`[data-f="${f}"]`).value;
  if (!val('body').trim()) return toast('Say what happened.', true);
  await api('/api/interactions', {
    method: 'POST',
    body: JSON.stringify({
      [`${scope}_id`]: +id, at: val('at'), channel: val('channel'),
      direction: val('direction'), body: val('body'),
    }),
  });
  toast('Logged.');
  // The panel this form is inside — not a lookup that could find another view's.
  await drawTimeline(b.closest('[data-log-out]') || panelFor(b, target), scope, id);
};

click.unlog = async (iid, b) => {
  const box = b.closest('[data-log-out]');
  await api(`/api/interactions/${iid}`, { method: 'DELETE' });
  const [scope, id] = box.dataset.logOut.split(':');
  await drawTimeline(box, scope, id);
};
