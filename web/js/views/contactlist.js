/* Recruiters, redesign 07 (2026-12-19): the parts of the list the prompt added.

   Owns: the filter chips, the Reach cell (email and phone in one), the row's
   ⋯ menu, and paging the list 50 at a time. Pure markup and one number; the
   handlers that redraw are in contacts.js, which imports this file (imports
   point downward; this one imports nothing that draws).
   Does not own the columns' order, the record, or any request. */

import { copyable, esc } from '../core.js';

/* The common filters as chips; the rest stay in the select, now "More filters".
   The values are the select's own, so a chip and the select never disagree. */
export const CHIPS = [['', 'All'], ['email', 'Has email'], ['phone', 'Has phone'],
  ['unmatched', 'Firm not on my list'], ['replied', 'Replied'], ['dropped', 'Set aside']];

export const chipsHtml = (filter, n) => CHIPS.map(([v, label]) => `<button class="chip"
  data-cchip="${v}" aria-pressed="${v === filter}">${label}${v === filter
  ? ` <span class="num">${n}</span>` : ''}</button>`).join('');

/* A number with fewer than ten digits cannot be dialled in the US, and it is
   usually a fragment the paste or the import cut short ("570 8326"). */
const short = (p) => p.replace(/\D/g, '').length < 10;

export const reachCell = (c) => `<div class="reach">
  ${c.email ? copyable(c.email) : '<span class="meta">No email</span>'}
  ${c.phone ? `<span>${copyable(c.phone)}${short(c.phone)
    ? ' <span class="bad">looks incomplete</span>' : ''}</span>` : ''}</div>`;

/* One ⋯ per row instead of five icons. The buttons keep their data attributes,
   so every handler and every panel they open is the one there was before. */
export const rowMenu = (c) => `<details class="row-menu">
  <summary aria-label="Actions for ${esc(c.name)}" title="Actions">⋯</summary>
  <div class="menu" role="menu">
    <button role="menuitem" data-log="contact:${c.id}">History</button>
    <button role="menuitem" data-psignal="${c.id}">Signal</button>
    <button role="menuitem" data-editc="${c.id}">Edit</button>
    ${c.dropped_at
    ? `<button role="menuitem" data-restorec="${c.id}" data-name="${esc(c.name)}">Restore</button>`
    : `<button role="menuitem" data-dropc="${c.id}" data-name="${esc(c.name)}"
        title="Keeps everything, hides them from the list">Set aside</button>`}
    <button role="menuitem" data-delc="${c.id}" data-name="${esc(c.name)}" class="danger">Delete</button>
  </div></details>`;

/* Paging. The list already scrolls in its own box; 500 rows of markup made
   every redraw slow and the scrollbar meaningless. */
export const PAGE = 50;
let page = 0;
export const resetPage = () => { page = 0; };
export const turnPage = (by) => { page += by; };
export function slice(rows) {
  page = Math.max(0, Math.min(page, Math.ceil(rows.length / PAGE) - 1));
  return rows.slice(page * PAGE, (page + 1) * PAGE);
}
export function pager(total) {
  if (total <= PAGE) return '';
  const from = page * PAGE + 1;
  const to = Math.min(total, from + PAGE - 1);
  return `<span class="meta">Showing ${from}–${to} of ${total}</span>
    <button class="btn-secondary" data-cpage="-1" ${page ? '' : 'disabled'}>Previous</button>
    <button class="btn-secondary" data-cpage="1" ${to < total ? '' : 'disabled'}>Next</button>`;
}
