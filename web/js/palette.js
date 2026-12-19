/* Jump anywhere: Ctrl+K, or the search button in the bar.

   One box that finds a screen, a firm or a recruiter. The pattern is Linear's
   and Attio's, and it earns its place here for one reason: 200 firms and 500
   recruiters live on two different screens, each with its own search box, and
   "where is Dana" should not start with choosing the right screen.

   Owns no data and no second search. Firms and recruiters come from the same
   `/api/companies?q=` and `/api/contacts?q=` the two tables use, so the palette
   cannot find something the table would not.

   Picking a firm or a person opens their RECORD. It used to land on the table
   with the query in its search box, which was one press short of what you
   wanted. The first firm that matches also offers the two things you most
   often came to do: log that they replied, and start them this week. Both go
   through the routes the screens use; the palette adds a way in, not a way of
   doing it.

   A native <dialog>: showModal() gives the focus trap, Esc and the backdrop
   for nothing. Ctrl+K itself is read in keys.js, with every other shortcut. */

import { api, avatar, el, esc, state, tierChip, toast } from './core.js';
import { click } from './actions.js';

const LIMIT = 6;          // per group; the table is where you go for the rest
let show = async () => {};
let seq = 0;              // drops a slow answer that arrives after a newer one

const screens = () => [...document.querySelectorAll('nav button[data-view]')]
  .map((b) => ({ view: b.dataset.view, label: b.querySelector('span').textContent.trim() }));

const row = (attrs, inner) =>
  `<li><button class="pal-row" ${attrs}>${inner}</button></li>`;

const group = (title, rows) => (rows.length
  ? `<li class="pal-group">${esc(title)}</li>${rows.join('')}` : '');

async function search(q) {
  const mine = ++seq;
  const out = el('#palette-out');
  const needle = q.trim().toLowerCase();
  const views = screens().filter((s) => s.label.toLowerCase().includes(needle));
  let firms = [];
  let people = [];
  let roles = [];
  // Two letters before asking the server: one letter matches most of the list.
  if (needle.length >= 2) {
    const p = encodeURIComponent(q.trim());
    [firms, people, roles] = await Promise.all([
      api(`/api/companies?q=${p}&limit=${LIMIT}`),
      api(`/api/contacts?q=${p}&limit=${LIMIT}`),
      api(`/api/roles?q=${p}&limit=${LIMIT}`).then((r) => r.roles).catch(() => []),
    ]);
  }
  if (mine !== seq) return;
  // Redesign 22 (2026-12-19): each row says where it goes, there is a Roles
  // group and an Actions group, and the foot says the keys.
  const acts = ACTIONS.filter(([, label]) => !needle || label.toLowerCase().includes(needle));
  out.innerHTML = group('Screens', views.map((s) =>
      row(`data-pal="view:${esc(s.view)}"`, `<span>${esc(s.label)}</span><span class="pal-route">/${esc(s.view)}</span>`)))
    + group('Actions', acts.map(([key, label, note]) =>
      row(`data-pal="act:${key}"`, `<span>${esc(label)}</span><span class="meta">${esc(note)}</span>`)))
    + group('Companies', firms.map((c) =>
      row(`data-pal="firm:${c.id}"`,
        `${tierChip(c.tier)} <span>${esc(c.name)}</span>
         <span class="meta">${esc([c.hq, c.status].filter(Boolean).join(' · '))}</span>`)))
    + group('Roles', roles.map((x) =>
      row(`data-pal="role:${esc(x.title)}"`, `<span>${esc(x.title)}</span>
         <span class="meta">${esc([x.company, x.location].filter(Boolean).join(' · '))}</span>`)))
    + group('Do', actions(firms[0]))
    + group('Recruiters', people.map((c) =>
      row(`data-pal="person:${c.id}:${esc(c.name)}"`,
        `${avatar(c.name)} <span>${esc(c.name)}</span>
         <span class="meta">${esc(c.company_name || c.email || '')}</span>`)))
    || `<li class="empty">Nothing matches "${esc(q.trim())}". Try a firm, a
        recruiter's name or an email address.</li>`;
}

// [key, label, what it does]: the three things you do from anywhere.
const ACTIONS = [['capture', 'Capture', 'paste a profile, a list or a job post'],
  ['track', 'Track a job', 'in Applications'], ['startday', 'Start my day', 'on Today']];

/* What you can do to the first firm found, without opening it first. Start is
   offered only to a firm that has not been started: the same test the firm's
   own record uses, so the two cannot offer different things. */
function actions(c) {
  if (!c) return [];
  const fresh = !c.started_at && c.status === state.statuses[0];
  return [
    row(`data-pal="reply:${c.id}"`, `<span>Log a reply from ${esc(c.name)}</span>`),
    ...(fresh ? [row(`data-pal="start:${c.id}"`,
      `<span>Start ${esc(c.name)}</span><span class="meta">research, apply, outreach</span>`)] : []),
  ];
}

/** Exported for keys.js, which owns Ctrl+K along with every other shortcut. */
export function open() {
  const d = el('#palette');
  if (d.open) return;
  el('#palette-in').value = '';
  d.showModal();
  search('');
}

/* Screens switch; a firm or a person opens their table with the query typed
   into its own search box, so what you see is that screen's normal filtered
   state and clearing the box brings the whole list back. */
const BOX = { companies: '#q', contacts: '#c-q' };

/** Go to a screen, or to a table with `term` in its search box. Exported for
 *  the rail's Recent list, which is the same jump without the typing. */
export async function jump(kind, term) {
  if (kind === 'view') return show(term);
  el(BOX[kind]).value = term;
  await show(kind);
}

/** A recruiter's record, from anywhere: the Recruiters table narrowed to the
 *  name, then the row with that id opened. If the table no longer has them,
 *  dropped or deleted, you are left on the search that found nobody. */
export async function openPerson(id, name) {
  await jump('contacts', name);
  document.querySelector(`#contacts [data-record="${id}"]`)?.click();
}

/* The firm's record is firm.js's, reached through the action table and not an
   import: this file is part of the shell, and the shell importing a view is
   the wrong way round. */
const PICK = {
  view: (term) => show(term),
  firm: (id) => click.firm(id),
  person: (rest) => { const [id, ...n] = rest.split(':'); return openPerson(id, n.join(':')); },
  reply: async (id) => {
    await click.firm(id);
    // "They replied" is the direction, and the cursor goes where the line is typed.
    const form = el('#firm-record [data-log-form]');
    form.querySelector('[data-f="direction"]').value = 'in';
    form.querySelector('[data-f="body"]').focus();
  },
  role: async (title) => { el('#roles-q').value = title; await show('roles'); },
  act: async (key) => {
    if (key === 'capture') return show('paste');
    if (key === 'track') { await show('jobs'); return click.jobopen(); }
    await show('today');
    return click.startday();
  },
  start: async (id) => {
    const r = await api('/api/queue/start', {
      method: 'POST', body: JSON.stringify({ company_ids: [+id] }),
    });
    toast(`Started. ${r.tasks_created} tasks queued.`);
    await state.redraw();
  },
};

click.pal = async (value) => {
  const [kind, ...rest] = value.split(':');
  el('#palette').close();
  await PICK[kind](rest.join(':'));
};

export function initPalette(showView) {
  show = showView;
  const input = el('#palette-in');
  let timer = 0;
  input.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => search(input.value), 120);
  });
  // Arrow keys walk the results from the box; Enter takes the first one.
  el('#palette').addEventListener('keydown', (e) => {
    const rows = [...document.querySelectorAll('#palette-out .pal-row')];
    if (!rows.length) return;
    const at = rows.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') { e.preventDefault(); rows[(at + 1) % rows.length].focus(); }
    else if (e.key === 'ArrowUp') {
      e.preventDefault();
      (at <= 0 ? input : rows[at - 1]).focus();
    } else if (e.key === 'Enter' && document.activeElement === input) {
      e.preventDefault();
      rows[0].click();
    }
  });
  // A click on the backdrop lands on the dialog element itself.
  el('#palette').addEventListener('click', (e) => {
    if (e.target === e.currentTarget) e.currentTarget.close();
  });
}

click.palette = open;
