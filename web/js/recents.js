/* The rail's Recent list: the records you opened last, firms and people.

   claude.ai keeps your last conversations in the sidebar because the thing you
   want next is usually the thing you had open a minute ago. Here that thing is
   a person or a firm. Five of them, newest first, in localStorage like every
   other preference in this app: it is about your screen and it never leaves it.

   Stores a kind, an id and a name, nothing else, and trusts none of them.
   Pressing a firm asks the server for that id. Pressing a person searches the
   Recruiters table for the name and opens the row with that id if the table
   still has it; somebody since dropped or deleted is simply not there, and you
   are left on the search that found nobody. */

import { avatar, el, esc } from './core.js';
import { click } from './actions.js';
import { openPerson } from './palette.js';

const KEY = 'staffing.recents';
const KEEP = 5;

function load() {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || '[]');
    // Entries written before firms were kept here have no kind: they are people.
    return Array.isArray(v) ? v.map((r) => ({ kind: 'person', ...r })) : [];
  } catch { return []; }
}

const mark = (r) => (r.kind === 'firm'
  ? `<span class="avatar sq" aria-hidden="true">${esc((r.name || '?')[0].toUpperCase())}</span>`
  : avatar(r.name));

function draw() {
  const items = load();
  el('#rail-recents').hidden = !items.length;
  el('#rail-recents-list').innerHTML = items.map((r) => `
    <button data-recent="${r.id}" data-kind="${r.kind}" data-name="${esc(r.name)}"
      title="Open ${esc(r.name)}'s record">${mark(r)}<span>${esc(r.name)}</span></button>`).join('');
}

/** `kind` is 'person' or 'firm'. The two have separate id spaces, so an entry
 *  is the same entry only when both match. */
export function noteRecent(c, kind = 'person') {
  const items = [{ kind, id: c.id, name: c.name },
    ...load().filter((r) => !(r.id === c.id && r.kind === kind))].slice(0, KEEP);
  try { localStorage.setItem(KEY, JSON.stringify(items)); } catch { /* private mode */ }
  draw();
}

click.recent = async (id, b) => {
  // Also pressed from inside the firm's record, which has to get out of the way.
  document.querySelector('dialog[open]')?.close();
  if (b.dataset.kind === 'firm') return click.firm(id);
  await openPerson(id, b.dataset.name);
};

draw();
