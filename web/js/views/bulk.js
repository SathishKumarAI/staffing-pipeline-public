/* Several recruiters at once: tick rows, then drop, restore or export them.

   Dropping thirty people from one bad import was thirty forms. Attio and Ashby
   both put a tick on the row and an action bar over the table; this is that.

   It adds no route. Drop and restore are the same two calls the row's own
   buttons make, one per person, so a bulk drop is exactly thirty single drops:
   each one is a filter and not an edit, each takes the same allow-listed
   reason, each can be restored. One at a time and in order, so a failure
   stops at a known person and the toast says how many went through.

   Export is built here from the rows already on screen, not fetched: the
   server's export answers "everyone the filter matches", and this one answers
   "the ones I ticked".

   contacts.js owns the table. It hands this file the rows on screen and the
   drop reasons, and calls `resetBulk()` after each draw, because a redraw
   replaces the checkboxes and a selection that survives its own boxes is a
   count of nothing. */

import { api, el, esc, state, toast } from '../core.js';
import { changeById, change, clickById } from '../actions.js';

let rowsNow = () => [];
let reasons = () => ({});

const boxes = () => [...document.querySelectorAll('#contacts [data-sel]')];
const picked = () => {
  const ids = new Set(boxes().filter((b) => b.checked).map((b) => +b.dataset.sel));
  return rowsNow().filter((c) => ids.has(c.id));
};

function drawBar() {
  const sel = picked();
  const all = boxes();
  const dropped = el('#c-filter').value === 'dropped';
  el('#c-bulk').hidden = !sel.length;
  el('#c-bulk-n').textContent = `${sel.length} selected`;
  // On the Dropped list the thing to do with a selection is to bring it back.
  el('#c-bulk-reason').hidden = dropped;
  el('#c-bulk-go').textContent = dropped ? 'Restore them' : 'Drop them';
  const head = el('#c-sel-all');
  if (head) {
    head.checked = all.length > 0 && sel.length === all.length;
    head.indeterminate = sel.length > 0 && sel.length < all.length;
  }
}

export function resetBulk() {
  const r = el('#c-bulk-reason');
  if (!r.options.length) {
    r.innerHTML = Object.entries(reasons()).map(([k, label]) =>
      `<option value="${esc(k)}">${esc(label)}</option>`).join('');
  }
  drawBar();
}

export function initBulk(getRows, getReasons) {
  rowsNow = getRows;
  reasons = getReasons;
}

change.sel = drawBar;
changeById['c-sel-all'] = (t) => {
  boxes().forEach((b) => { b.checked = t.checked; });
  drawBar();
};
clickById['c-bulk-clear'] = () => {
  boxes().forEach((b) => { b.checked = false; });
  drawBar();
};

clickById['c-bulk-go'] = async (b) => {
  const sel = picked();
  const dropped = el('#c-filter').value === 'dropped';
  const reason = el('#c-bulk-reason').value;
  b.disabled = true;
  let done = 0;
  try {
    for (const c of sel) {
      await api(`/api/contacts/${c.id}/${dropped ? 'restore' : 'drop'}`, dropped
        ? { method: 'POST' }
        : { method: 'POST', body: JSON.stringify({ reason, note: '' }) });
      done += 1;
    }
    toast(dropped
      ? `${done} back on the list, exactly as they were.`
      : `${done} dropped. Nothing was deleted: they are under "Dropped" in the filter.`);
  } catch (err) {
    // Say how far it got. "Something failed" after 12 of 30 leaves you unable
    // to tell which 12.
    toast(`${done} of ${sel.length} done, then: ${err.message}`, true);
  } finally {
    b.disabled = false;
    await state.redraw();
  }
};

/* One cell. Quoted always, quotes doubled, and a leading = + - @ defused: a
   name like "=HYPERLINK(...)" must open in a spreadsheet as text. */
const cell = (v) => {
  const s = String(v ?? '');
  return `"${(/^[=+\-@]/.test(s) ? `'${s}` : s).replace(/"/g, '""')}"`;
};

clickById['c-bulk-export'] = () => {
  const sel = picked();
  const lines = [['Name', 'Title', 'Company', 'Email', 'Phone', 'LinkedIn', 'Captured'],
    ...sel.map((c) => [c.name, c.title, c.company_name || c.company_raw, c.email, c.phone,
      c.profile_url, c.created_at])];
  const url = URL.createObjectURL(new Blob(
    [lines.map((l) => l.map(cell).join(',')).join('\r\n')], { type: 'text/csv' }));
  const a = Object.assign(document.createElement('a'),
    { href: url, download: `recruiters-selected-${sel.length}.csv` });
  a.click();
  URL.revokeObjectURL(url);
  toast(`${sel.length} exported.`);
};
