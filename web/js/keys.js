/* The keyboard: every shortcut in the app, in one listener.

   Linear's rule, which is the right one for a tool you sit in all day: the
   thing you do fifty times should not need the pointer. `g` then a letter goes
   to a screen, `j` and `k` walk the rows, Enter opens the one you are on, `/`
   puts you in the screen's search box, `?` shows this list.

   This is the one global listener that is not in main.js. A shortcut is not a
   click or a change, so it has no place in the action table. Ctrl+K lived in
   palette.js on its own listener; it is here now so that there is one place
   where keys are read and one place where they are ignored.

   When they are ignored: while you are typing in a field, and while a dialog
   is open. A record is modal, and `j` in its notes box must type a j. Ctrl+K
   is the exception, and only when no other dialog is open. */

import { el } from './core.js';
import { click } from './actions.js';

/* The letter after `g`. The help sheet in index.html lists the same ten, and
   tests/test_screen_urls.py checks the two agree with the screens. */
export const GO = {
  t: 'today', n: 'journal', b: 'board', w: 'queue', r: 'review', c: 'companies',
  p: 'contacts', k: 'network', v: 'paste', x: 'crm', i: 'insights', y: 'strategy', m: 'me', h: 'playbook', o: 'roles', j: 'jobs', s: 'status', e: 'practice', d: 'docs', a: 'activity', u: 'settings',
};
const G_WINDOW_MS = 1500;      // how long `g` waits for its letter

/* What j and k walk: the rows of whatever screen is showing. A table's data
   rows (the ones with an actions cell, not the panel rows between them), or
   the cards on Today, This week and the Board. */
const ROWS = ':is(tbody tr:has(> td.row-actions), .card, .bcard)';
const screen = () => document.querySelector('main > section:not([hidden])');

function move(by) {
  const rows = [...screen().querySelectorAll(ROWS)].filter((r) => r.offsetParent);
  if (!rows.length) return;
  const at = rows.findIndex((r) => r.classList.contains('kb-row'));
  const next = rows[Math.max(0, Math.min(rows.length - 1, at < 0 ? 0 : at + by))];
  rows[at]?.classList.remove('kb-row');
  next.classList.add('kb-row');
  next.scrollIntoView({ block: 'nearest' });
}

export function initKeys(show, openPalette) {
  let gAt = 0;
  document.addEventListener('keydown', (e) => {
    const dialog = document.querySelector('dialog[open]');
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      if (!dialog) openPalette();
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey || dialog) return;
    if (e.target.closest('input, textarea, select, [contenteditable]')) return;

    const k = e.key;
    if (gAt && Date.now() - gAt < G_WINDOW_MS && GO[k]) {
      gAt = 0;
      e.preventDefault();
      return show(GO[k]);
    }
    gAt = k === 'g' ? Date.now() : 0;
    if (k === '?') { e.preventDefault(); return el('#keys-help').showModal(); }
    if (k === '/') {
      const box = screen().querySelector('input[placeholder^="Search"]');
      if (box) { e.preventDefault(); box.focus(); }
      return undefined;
    }
    if (k === 'j' || k === 'k') { e.preventDefault(); return move(k === 'j' ? 1 : -1); }
    if (k === 'Enter') {
      // The record of the row you are on: the name is the button that opens it.
      screen().querySelector('.kb-row :is([data-record], [data-firm])')?.click();
    }
    return undefined;
  });
  // A click on the backdrop lands on the dialog element itself.
  el('#keys-help').addEventListener('click', (e) => {
    if (e.target === e.currentTarget) e.currentTarget.close();
  });
}

click.keys = () => el('#keys-help').showModal();
click.keysclose = () => el('#keys-help').close();
