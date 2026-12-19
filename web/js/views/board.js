/* Where every firm in play stands, and how long it has stood there.

   Columns are the statuses the rest of the app already uses — the board invents
   no stage of its own. Only companies in play appear: 200 cards in a Not
   Started column would be a wall, not a board.

   Drag is HTML5 `draggable` plus `dragover`/`drop`, about a dozen lines and no
   library. Every card also keeps its status <select> (shown as "Move"), so the
   board works with a keyboard: dragging is the shortcut, not the only way.

   Redesign 03 (2026-12-19): no count strip (the column heads carry the
   counts), a tier filter, and empty stages folded into one narrow column
   whose rows are still drop targets. Applied and Recruiter Contacted always
   show, because they are the next places a firm goes. */

import { api, avatar, el, esc, state, tierChip, toast } from '../core.js';
import { change, changeById, click } from '../actions.js';
import { drawStats } from '../stats.js';

const stage = (n) => (n === null ? 'not started yet'
  : n === 0 ? 'moved today' : `${n} day${n === 1 ? '' : 's'} here`);
// The same figure, as short as it can be said: the badge on the card. The
// long form is its tooltip.
const age = (n) => (n === null ? '–' : n === 0 ? 'today' : `${n}d`);
const STALE_DAYS = 14;          // past this the age is red: the firm has stalled
const ALWAYS = ['Applied', 'Recruiter Contacted'];
const next = (c) => {
  if (!c.contact_name) return 'Find a recruiter';
  const i = state.statuses.indexOf(c.status);
  return i >= 0 && i < state.statuses.length - 1 ? `Move to ${state.statuses[i + 1]}` : '';
};

function card(c) {
  return `
    <article class="bcard ${c.quiet ? 'quiet' : ''}" draggable="true" data-card="${c.id}">
      <div class="bcard-top">${tierChip(c.tier)}
        <button class="name-btn bcard-name" data-firm="${c.id}"
          title="Open ${esc(c.name)}'s record">${esc(c.name)}</button>
        <span class="age ${c.days_in_stage > STALE_DAYS ? 'stale' : ''}" title="${esc(stage(c.days_in_stage))}">${age(c.days_in_stage)}</span></div>
      <!-- Who you know there, or that you know nobody: a card with no name on
           it is a firm you cannot write to yet, and that is worth seeing. -->
      <div class="bcard-meta">${c.contact_name
        ? `<span class="person">${avatar(c.contact_name)}<span>${esc(c.contact_name)}${
            c.contacts_n > 1 ? ` <span class="meta">+${c.contacts_n - 1}</span>` : ''}</span></span>`
        : '<span class="no-rec">No recruiter named yet</span>'}${c.quiet
        ? ' <span class="warn">no reply</span>' : ''}</div>
      <!-- data-bstatus, not data-status: the Companies table owns that one and
           its handler redraws the table, which would leave this card sitting in
           its old column. A view owns its own controls. -->
      <div class="bcard-foot"><span class="meta">${next(c) ? `Next: ${esc(next(c))}` : ''}</span>
      <select data-bstatus="${c.id}" class="bmove" title="Move without dragging"
        aria-label="Move ${esc(c.name)} to a stage"><option value="" selected>Move</option>${state.statuses
        .filter((s) => s !== c.status).map((s) => `<option>${s}</option>`).join('')}</select></div>
    </article>`;
}

export async function drawBoard() {
  const b = await api('/api/board');
  const tier = el('#b-tier').value;
  const hide = el('#b-hide').checked;
  const cards = (s) => b.cards[s].filter((c) => !tier || String(c.tier) === tier);
  el('#board-count').textContent = b.in_play
    ? `${b.in_play} firm${b.in_play === 1 ? '' : 's'} in play. Drag a card to move it, or use its Move menu.`
    : 'Nothing in play yet. Start a few companies on This week.';

  const shown = b.columns.filter((s) => !hide || cards(s).length || ALWAYS.includes(s));
  const folded = b.columns.filter((s) => !shown.includes(s));
  el('#board').innerHTML = shown.map((s, i) => `
    <section class="bcol" data-drop="${esc(s)}">
      <h3><span class="stage-dot s${b.columns.indexOf(s)}"></span>${esc(s)} <span class="n">${cards(s).length}</span></h3>
      <div class="bcol-cards">${cards(s).map(card).join('')
        || '<p class="drop-zone">Drop a firm here when you reach this stage</p>'}</div>
    </section>`).join('')
    + (folded.length ? `<section class="bcol bcol-folded" aria-label="Empty stages, hidden">
      <h3>Empty, hidden</h3>
      ${folded.map((s) => `<div class="folded-stage" data-drop="${esc(s)}">${esc(s)} <span class="n">0</span></div>`).join('')}
    </section>` : '');
}

for (const id of ['b-tier', 'b-hide']) changeById[id] = () => drawBoard();

/* The keyboard path. Same PATCH the drag uses, so a status change logs itself
   in exactly one place no matter how it was made. */
change.bstatus = async (t) => {
  if (!t.value) return;
  await api(`/api/companies/${t.dataset.bstatus}`, {
    method: 'PATCH', body: JSON.stringify({ status: t.value }),
  });
  toast(`Moved to ${t.value}.`);
  await drawBoard();
  await drawStats();
};

/* --------------------------------------------------------------------- drag */
/* Registered on the board element rather than through actions.js: these are
   drag events on cards and columns, not clicks on buttons, and the registry is
   for buttons. */

let dragging = null;

el('#board').addEventListener('dragstart', (e) => {
  const c = e.target.closest('[data-card]');
  if (!c) return;
  dragging = c.dataset.card;
  c.classList.add('dragging');
  // Firefox will not start a drag at all without data set on the transfer.
  e.dataTransfer.setData('text/plain', dragging);
  e.dataTransfer.effectAllowed = 'move';
});

el('#board').addEventListener('dragend', (e) => {
  e.target.closest('[data-card]')?.classList.remove('dragging');
  document.querySelectorAll('#board .over').forEach((x) => x.classList.remove('over'));
  dragging = null;
});

el('#board').addEventListener('dragover', (e) => {
  const col = e.target.closest('[data-drop]');
  if (!col || !dragging) return;
  e.preventDefault();                       // without this, drop never fires
  e.dataTransfer.dropEffect = 'move';
  col.classList.add('over');
});

el('#board').addEventListener('dragleave', (e) => {
  const col = e.target.closest('[data-drop]');
  if (col && !col.contains(e.relatedTarget)) col.classList.remove('over');
});

el('#board').addEventListener('drop', async (e) => {
  const col = e.target.closest('[data-drop]');
  const id = dragging || e.dataTransfer.getData('text/plain');
  if (!col || !id) return;
  e.preventDefault();
  const status = col.dataset.drop;
  const from = document.querySelector(`[data-card="${id}"]`)?.closest('[data-drop]')?.dataset.drop;
  if (from === status) return;              // dropped where it already was
  try {
    // The same PATCH the table and the select use, so the status change logs
    // itself exactly once, in one place.
    await api(`/api/companies/${id}`, {
      method: 'PATCH', body: JSON.stringify({ status }),
    });
    toast(`Moved to ${status}.`);
    await drawBoard();
    await drawStats();
  } catch (err) { toast(err.message, true); }
});
