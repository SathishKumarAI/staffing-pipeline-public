/* Playbook: what to say to a recruiter and a hiring manager, and what to ask.

   Owns: drawing ../../playbook.json, the section buttons and the search box.
   Does not own the words: every item is in playbook.json, each with the pages
   it was taken from. To add or correct advice, edit that file; nothing here
   names a question.

   Three kinds of item, and the file's `kind` picks the drawing:
     qa       a question, why it is asked, what to say, what to avoid; also a
              template or a prompt, whose title starts with that word
     tip      a title and a paragraph
     compare  a choice, with each option's pros, cons and when it fits */

import { el, esc } from '../core.js';
import { click } from '../actions.js';
import './copy.js';

let book = null;       // fetched once; it is a static file
let section = '';      // '' is every section

/* A source with no address is a document of your own, named and not linked. */
const sources = (list) => (list?.length ? `<p class="pb-src">From: ${list.map((s) => (/^https:\/\//.test(s.url)
  ? `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.title)}</a>`
  : esc(s.title))).join(', ')}</p>` : '');

const copyBtn = (text) => `<button class="icon-btn" data-copyval="${esc(text)}"
  title="Copy this answer" aria-label="Copy this answer">
  <svg class="ic" viewBox="0 0 24 24"><use href="#i-copy"/></svg></button>`;

const DRAW = {
  qa: (it) => `<details class="pb-item">
    <summary>${esc(it.q)}</summary>
    <div class="pb-body">
      ${it.why ? `<p><b>${/^(Template|Prompt):/.test(it.q) ? 'When to use it.' : 'Why they ask.'}</b> ${esc(it.why)}</p>` : ''}
      ${it.say ? `<div class="pb-say"><p>${esc(it.say)}</p>${copyBtn(it.say)}</div>` : ''}
      ${it.avoid ? `<p><b>Avoid.</b> ${esc(it.avoid)}</p>` : ''}
      ${sources(it.sources)}
    </div></details>`,
  tip: (it) => `<details class="pb-item">
    <summary>${esc(it.title)}</summary>
    <div class="pb-body"><p>${esc(it.text)}</p>${sources(it.sources)}</div></details>`,
  compare: (it) => `<details class="pb-item">
    <summary>${esc(it.title)}</summary>
    <div class="pb-body">
      <div class="scroll"><table class="pb-compare">
        <thead><tr><th></th><th>For</th><th>Against</th><th>Fits when</th></tr></thead>
        <tbody>${it.options.map((o) => `<tr><td><b>${esc(o.name)}</b></td>
          <td><ul>${o.pros.map((p) => `<li>${esc(p)}</li>`).join('')}</ul></td>
          <td><ul>${o.cons.map((c) => `<li>${esc(c)}</li>`).join('')}</ul></td>
          <td>${esc(o.best_when || '')}</td></tr>`).join('')}</tbody>
      </table></div>
      ${sources(it.sources)}
    </div></details>`,
};

/* A search looks in every word of an item, sources excluded: searching "rate"
   should not return everything Indeed wrote. */
const text = (it) => JSON.stringify({ ...it, sources: undefined }).toLowerCase();

function render() {
  const q = el('#pb-q').value.trim().toLowerCase();
  /* Redesign 18 (2026-12-19): the sections as a list at the left with how
     many items each holds that match the search, in place of wrapping tabs. */
  const hits = (s) => s.items.filter((it) => DRAW[it.kind] && (!q || text(it).includes(q))).length;
  const total = book.sections.reduce((n, s) => n + hits(s), 0);
  el('#pb-sections').innerHTML = [{ id: '', title: 'Everything', n: total },
    ...book.sections.map((s) => ({ id: s.id, title: s.title, n: hits(s) }))]
    .map((s) => `<button class="${s.id === section ? 'on' : ''}" aria-current="${s.id === section}"
      data-pbsection="${esc(s.id)}"><span>${esc(s.title)}</span><span class="num">${s.n}</span></button>`).join('');
  let shown = 0;
  el('#pb-out').innerHTML = book.sections
    .filter((s) => !section || s.id === section)
    .map((s) => {
      const items = s.items.filter((it) => DRAW[it.kind] && (!q || text(it).includes(q)));
      if (!items.length) return '';
      shown += items.length;
      // One box per section, so on a wide screen two sections sit side by
      // side and opening a question lengthens only its own.
      return `<div class="pb-sec"><h2>${esc(s.title)}</h2>
        ${s.intro ? `<p class="hint">${esc(s.intro)}</p>` : ''}
        ${items.map((it) => DRAW[it.kind](it)).join('')}</div>`;
    }).join('') || `<p class="empty">Nothing here says "${esc(q)}". Try one word.</p>`;
  const all = book.sections.reduce((n, s) => n + s.items.length, 0);
  el('#pb-count').textContent = shown === all ? `${all} items` : `${shown} of ${all} shown`;
  // A search opens what it found: a closed row would hide the word you looked for.
  if (q) el('#pb-out').querySelectorAll('details').forEach((d) => { d.open = true; });
}

export async function drawPlaybook() {
  if (!book) {
    const r = await fetch('/playbook.json');
    if (!r.ok) throw new Error('The playbook file did not load.');
    book = await r.json();
  }
  render();
}

click.pbsection = (id) => { section = id; render(); };

/** Show one section, from another screen (a firm's stage points here). */
export function showSection(id) {
  section = id;
  if (book) render();
}
el('#pb-q').addEventListener('input', () => { if (book) render(); });

