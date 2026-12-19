/* Help: what each screen, block and button is for.

   Owns: the #help panel, the ? in the top bar that opens it for the screen you
   are on, the whole manual opened from Settings, and folding the long
   explanations away until they are asked for. Since the 2026-12-19 redesign
   there is no i beside each heading: one ? per screen, one panel.
   Does not own the words: they are ../help.json, which is also what
   scripts/build_manual.py turns into docs/MANUAL.md. Edit the JSON, run the
   script, and the app and the document say the same thing.

   A block names where it is on its screen (`match`, the exact text of an
   <h2>; or `at`, a selector). Tests keep those true; the panel lists them all.

   Folding: a screen's explanatory paragraphs (p.hint with no id) are hidden
   once the screen is drawn, and their words are shown in the help instead.
   The owner asked for this on 2026-12-13: the explanations are for the day
   you need them, and every other day they were a paragraph to scroll past. A
   hint WITH an id is a status line the app writes ("Read 47 of 47 boards"),
   and stays. */

import { el, esc } from './core.js';
import { click } from './actions.js';

let book = null;
const load = async () => {
  if (!book) {
    const r = await fetch('/help.json');
    if (!r.ok) throw new Error('The help file did not load.');
    book = await r.json();
  }
  return book;
};

const list = (items) => items.map((x) => `<dt>${esc(x.name)}</dt><dd>${esc(x.text)}</dd>`).join('');
const notes = (texts) => (texts.length ? `<h4>More about it</h4>${texts.map((t) =>
  `<p>${esc(t)}</p>`).join('')}` : '');
const said = (p) => p.textContent.replace(/\s+/g, ' ').trim();

const screenHtml = (s, only, folded = []) => `
  <p>${esc(s.what)}</p>
  ${only ? `<dl>${list([only])}</dl>`
    : (s.blocks.length ? `<h4>What is on it</h4><dl>${list(s.blocks)}</dl>` : '')}
  ${notes(folded)}
  ${s.buttons.length ? `<h4>Buttons</h4><dl>${list(s.buttons)}</dl>` : ''}`;

function open(title, html) {
  el('#help-title').textContent = title;
  // The body, never the dialog: toast() may be living inside an open dialog.
  el('#help-body').innerHTML = html;
  const d = el('#help');
  if (!d.open) d.showModal();
  el('#help-body').scrollTop = 0;
}

// The URL, not the lit sidebar row: Docs lights Library, Activity lights Settings.
const current = () => location.pathname.replace(/^\/+|\/+$/g, '') || 'today';
const section = (view) => el(`#view-${view}`);
const foldedIn = (root) => [...root.querySelectorAll('p.hint.folded')].map(said).filter(Boolean);

click.help = async () => {
  const view = current();
  const s = (await load()).screens[view];
  if (s) open(s.title, screenHtml(s, null, foldedIn(section(view))));
};

click.manual = async () => {
  const h = await load();
  open('Manual', `<p>${esc(h.about)}</p>
    <h4>Everywhere</h4><dl>${list(h.general)}</dl>
    ${Object.values(h.screens).map((s) => `<h3>${esc(s.title)}</h3>${screenHtml(s)}`).join('')}`);
};

click.helpclose = () => el('#help').close();

/* Called after a screen is drawn: fold the explanations away; their words
   are in the panel. */
export async function decorateHelp(view) {
  const s = (await load()).screens[view];
  if (!s) return;
  const sec = section(view);
  /* Only a screen's own explanations. Not a line inside a table row, a
     list, a form or a card (Recruiters has one per row, 505 of them), and
     not the Playbook's section introductions, which are its content. The
     local-model note has an id but is three lines of explanation. */
  sec.querySelectorAll('p.hint:not([id]), #llm-status').forEach((p) => {
    if (!p.closest('table, ul, form, .card, .log-panel, #pb-out')) p.classList.add('folded');
  });
}
