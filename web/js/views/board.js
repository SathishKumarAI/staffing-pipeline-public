/* Where every firm in play stands, and how long it has stood there.

   Columns are the statuses the rest of the app already uses — the board invents
   no stage of its own. Only companies in play appear: 200 cards in a Not
   Started column would be a wall, not a board.

   Drag is HTML5 `draggable` plus `dragover`/`drop`, about a dozen lines and no
   library. Every card also keeps its status <select>, so the board works with a
   keyboard: dragging is the shortcut, not the only way. */

import { api, avatar, el, esc, state, tierChip, toast } from '../core.js';
import { change, click } from '../actions.js';
import { drawStats } from '../stats.js';

const stage = (n) => (n === null ? 'not started yet'
  : n === 0 ? 'moved today' : `${n} day${n === 1 ? '' : 's'} here`);
// The same figure, as short as it can be said: the badge on the card. The
// long form is its tooltip.
const age = (n) => (n === null ? '–' : n === 0 ? 'today' : `${n}d`);

function card(c) {
  return `
    <article class="bcard ${c.quiet ? 'quiet' : ''}" draggable="true" data-card="${c.id}">
      <div class="bcard-top">${tierChip(c.tier)}
        <button class="name-btn bcard-name" data-firm="${c.id}"
          title="Open ${esc(c.name)}'s record">${esc(c.name)}</button>
        <span class="age" title="${esc(stage(c.days_in_stage))}">${age(c.days_in_stage)}</span></div>
      <!-- Who you know there, or that you know nobody: a card with no name on
           it is a firm you cannot write to yet, and that is worth seeing. -->
      <div class="bcard-meta">${c.contact_name
        ? `<span class="person">${avatar(c.contact_name)}<span>${esc(c.contact_name)}${
            c.contacts_n > 1 ? ` <span class="meta">+${c.contacts_n - 1}</span>` : ''}</span></span>`
        : '<span>no recruiter named</span>'}${c.quiet
        ? ' <span class="warn">no reply</span>' : ''}</div>
      <!-- data-bstatus, not data-status: the Companies table owns that one and
           its handler redraws the table, which would leave this card sitting in
           its old column. A view owns its own controls. -->
      <select data-bstatus="${c.id}" title="Move without dragging">${state.statuses.map((s) =>
        `<option ${c.status === s ? 'selected' : ''}>${s}</option>`).join('')}</select>
    </article>`;
}

export async function drawBoard() {
  const b = await api('/api/board');
  el('#board-count').textContent = b.in_play
    ? 'Drag a card to another column, or use the stage menu on it.'
    : 'Nothing in play yet — start a few companies on This week.';

  /* Every stage and its count in one strip, the way Greenhouse heads a
     pipeline. The columns below scroll sideways and six of the eight fit at
     1440px, so Offer and Closed sat past the fold with only a gradient saying
     so. The strip always shows all eight, and a cell brings its column into
     view. Counts are what is in each stage NOW: nothing here claims a firm
     "passed through" a stage, because the app does not know that. */
  el('#board-stages').innerHTML = b.columns.map((s) => `
    <button class="stat ${b.cards[s].length ? '' : 'zero'}" data-stage="${esc(s)}"
      title="Show the ${esc(s)} column">
      <b>${b.cards[s].length}</b><span>${esc(s)}</span></button>`).join('');

  el('#board').innerHTML = b.columns.map((s) => `
    <section class="bcol" data-drop="${esc(s)}">
      <h3>${esc(s)} <span class="n">${b.cards[s].length}</span></h3>
      <div class="bcol-cards">${b.cards[s].map(card).join('')}</div>
    </section>`).join('');
}

/* Scrolls the board, not the page. scrollIntoView moved both, and slid the
   strip you had just pressed under the sticky bar. */
click.stage = (s) => {
  const board = el('#board');
  const col = [...board.children].find((c) => c.dataset.drop === s);
  if (col) board.scrollTo({ left: col.offsetLeft - board.offsetLeft, behavior: 'smooth' });
};

/* The keyboard path. Same PATCH the drag uses, so a status change logs itself
   in exactly one place no matter how it was made. */
change.bstatus = async (t) => {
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
  document.querySelectorAll('.bcol.over').forEach((x) => x.classList.remove('over'));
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
