/* Help: what each screen, block and button is for.

   Owns: the #help dialog, the i in the top bar, the small i put beside a
   heading or a block, the whole manual opened from Settings, and folding the
   long explanations away until they are asked for.
   Does not own the words: they are ../help.json, which is also what
   scripts/build_manual.py turns into docs/MANUAL.md. Edit the JSON, run the
   script, and the app and the document say the same thing.

   A block is found on its screen in one of two ways:
     match  the exact text of an <h2>. The i goes at the end of the heading.
     at     a CSS selector, for a block with no heading. The i goes in a thin
            row above it.
   A block with neither is listed in the screen's help only.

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

const current = () => document.querySelector('nav button.active')?.dataset.view || 'today';
const section = (view) => el(`#view-${view}`);
const foldedIn = (root) => [...root.querySelectorAll('p.hint.folded')].map(said).filter(Boolean);

click.help = async () => {
  const view = current();
  const s = (await load()).screens[view];
  if (s) open(s.title, screenHtml(s, null, foldedIn(section(view))));
};

click.helpblock = async (name, b) => {
  const view = current();
  const s = (await load()).screens[view];
  const block = s?.blocks.find((x) => x.name === name);
  if (!block) return;
  // The paragraph folded away under this heading belongs to this block.
  const next = b.closest('h2')?.nextElementSibling;
  const folded = next?.matches('p.hint.folded') ? [said(next)] : [];
  open(`${s.title}: ${block.name}`, screenHtml(s, block, folded));
};

click.manual = async () => {
  const h = await load();
  open('Manual', `<p>${esc(h.about)}</p>
    <h4>Everywhere</h4><dl>${list(h.general)}</dl>
    ${Object.values(h.screens).map((s) => `<h3>${esc(s.title)}</h3>${screenHtml(s)}`).join('')}`);
};

click.helpclose = () => el('#help').close();

const iButton = (name) => `<button class="help-i" data-helpblock="${esc(name)}"
  title="What is this?" aria-label="What is ${esc(name)}?"><svg class="ic"
  viewBox="0 0 24 24"><use href="#i-info"/></svg></button>`;

/* Called after a screen is drawn: fold the explanations, and put an i on each
   block the help file knows. The button holds an icon and no text: the top
   bar reads a heading's textContent, and a letter in it would join the
   heading's own words. */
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

  const byHeading = new Map(s.blocks.filter((b) => b.match).map((b) => [b.match, b.name]));
  sec.querySelectorAll('h2').forEach((h) => {
    if (h.querySelector('[data-helpblock]')) return;
    const name = byHeading.get(h.textContent.trim());
    if (name) h.insertAdjacentHTML('beforeend', ` ${iButton(name)}`);
  });
  s.blocks.filter((b) => b.at).forEach((b) => {
    const target = sec.querySelector(b.at);
    if (!target || target.previousElementSibling?.dataset.helpfor === b.name) return;
    target.insertAdjacentHTML('beforebegin',
      `<div class="help-at" data-helpfor="${esc(b.name)}">${iButton(b.name)}</div>`);
  });
}
