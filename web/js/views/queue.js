/* This week: what to start, and how much is due.

   Owns the firms to start (a table since redesign 04, 2026-12-19), the picked
   count against 5 to 8 and the tier mix against the 20% cap, the one-line due
   banner that sends you to Today, and the exclusions. Also owns Done and
   Snooze for every task card, wherever it is drawn. */

import { api, el, esc, state, tierChip, toast } from '../core.js';
import { change, changeById, click, clickById } from '../actions.js';
import { drawStats } from '../stats.js';

let suggested = [];
const PICK = [5, 8];
const CAP = 0.2;                 // tier 2's share of a week, the rule in the hint

/* How many are ticked against 5 to 8, and their tier mix against the cap. */
function progress() {
  const ids = new Set([...document.querySelectorAll('[data-pick]:checked')].map((i) => +i.dataset.pick));
  const picked = suggested.filter((c) => ids.has(c.id));
  const n = picked.length;
  const by = [1, 2, 3, 4].map((t) => picked.filter((c) => c.tier === t).length);
  const over = n && by[1] / n > CAP;
  el('#start-picks').textContent = `Start ${n} firm${n === 1 ? '' : 's'}`;
  el('#start-picks').disabled = !n;
  el('#picks-progress').innerHTML = `
    <span class="meta"><b>${n}</b> of ${PICK[0]} to ${PICK[1]} picked</span>
    <span class="bar-track"><span class="bar-fill" style="width:${Math.min(100, (n / PICK[1]) * 100)}%"></span></span>
    <span class="tier-mix ${over ? 'over' : ''}" title="Tier mix of the picked firms">${by.map((k, i) =>
    (k ? `<span class="mix t${i + 1}" style="flex:${k}">T${i + 1} ${k}</span>` : '')).join('')}</span>
    <span class="meta ${over ? 'warn' : ''}">${over ? `Tier 2 is over ${CAP * 100}% of the picks` : `Tier 2 at most ${CAP * 100}%`}</span>`;
}
change.pick = () => progress();

export async function drawQueue() {
  const tier = el('#q-tier').value;
  const q = await api('/api/queue' + (tier ? `?tier=${tier}` : ''));
  const overdueIds = new Set(q.overdue.map((t) => t.id));
  el('#q-count').textContent = tier ? `Tier ${tier} only` : '';

  /* Due work is done on Today, where it is grouped by firm and has Your day
     beside it. Listing it again here was the same 21 cards on two screens. */
  const late = q.due.filter((t) => overdueIds.has(t.id)).length;
  el('#due').innerHTML = q.due.length ? `<div class="due-banner">
      <span><b>${q.due.length}</b> task${q.due.length === 1 ? '' : 's'} due${late ? `, ${late} overdue` : ''}.
      Handle them on Today.</span>
      <button class="btn-secondary" data-goview="today">Go to Today</button></div>` : '';

  suggested = q.suggested;
  el('#suggested').innerHTML = q.suggested.length ? `<div class="scroll"><table class="picks">
    <thead><tr><th class="sel"><span class="sr-only">Pick</span></th><th>Firm</th><th>HQ</th><th>Tier</th>
      <th>Why suggested</th><th class="row-actions"></th></tr></thead>
    <tbody>${q.suggested.map((c) => `<tr>
      <td class="sel"><input type="checkbox" data-pick="${c.id}" checked aria-label="Start ${esc(c.name)}"></td>
      <th scope="row"><span class="name">${esc(c.name)}</span>${c.verified ? ''
        : ' <span class="unverified">unverified, check it first</span>'}<span class="sub">${esc(c.category)}</span></th>
      <td>${esc(c.hq)}</td>
      <td>${tierChip(c.tier)}</td>
      <td><span class="badge why">${esc(state.tierLabels[c.tier] || '')}</span></td>
      <td class="row-actions">${c.category ? `<details class="row-menu"><summary aria-label="More for ${esc(c.name)}">⋯</summary>
        <div class="menu"><button data-exclude="${esc(c.category)}"
          title="Stop suggesting this whole category. Nothing on any company row changes.">Not my field</button></div></details>` : ''}</td>
    </tr>`).join('')}</tbody></table></div>` : '<p class="empty">Every company is already in play.</p>';
  progress();

  // The exclusions live on the week, not in a settings screen: a category you
  // ruled out in March is a decision that gets made again every Monday.
  el('#excluded').innerHTML = q.excluded.length
    ? `<p class="hint">Not suggested any more. Nothing on these companies was
       edited — restoring gives them back exactly as you left them, and anything
       already in play stayed there.</p>` + q.excluded.map((e) => `
      <span class="chip">${esc(e.category)}
        <span class="meta">${e.companies} firm(s)${e.in_play ? `, ${e.in_play} still in play` : ''}</span>
        <button data-restore="${esc(e.category)}" class="ghost">restore</button></span>`).join('')
    : '';
}

// Registered here, but fired from Today as well — so it redraws whatever is on
// screen rather than assuming the queue. A task ticked on Today used to stay
// visible because this redrew a hidden section.
/* The task card's checkbox. A change, not a click: only buttons are clicks. */
change.done = async (box) => {
  box.disabled = true;
  try { await click.done(box.dataset.done); } finally { box.disabled = false; }
};

click.done = async (taskId) => {
  await api(`/api/tasks/${taskId}/done`, { method: 'POST' });
  toast('Done. Outreach schedules its one follow-up automatically.');
  await state.redraw();
  await drawStats();
};

/* Registered here beside Done, and for the same reason: the card is drawn on
   Today, on This week and in a firm's record, and whichever is on screen is
   the one to redraw. The day is worked out in LOCAL time, like every other
   date in the app; the server refuses today, the past, and anything past 30
   days, so a wrong sum here is a 400 and not a silently wrong date. */
change.snooze = async (t) => {
  if (!t.value) return;
  const d = new Date();
  d.setDate(d.getDate() + +t.value);
  const until = d.toLocaleDateString('en-CA');
  await api(`/api/tasks/${t.dataset.snooze}/snooze`, {
    method: 'POST', body: JSON.stringify({ until }),
  });
  toast(`Put off to ${until}. The firm's history says so.`);
  await state.redraw();
};

clickById['start-picks'] = async () => {
  const ids = [...document.querySelectorAll('[data-pick]:checked')].map((i) => +i.dataset.pick);
  if (!ids.length) return toast('Nothing checked.', true);
  const r = await api('/api/queue/start', {
    method: 'POST', body: JSON.stringify({ company_ids: ids }),
  });
  toast(`${r.started} companies started · ${r.tasks_created} tasks queued`);
  await drawQueue();
  await drawStats();
};

click.exclude = async (category, b) => {
  // Two-step, like the delete button: this changes what you are shown every
  // week from now on, and one stray click should not do that silently.
  if (b.dataset.armed !== '1') {
    b.dataset.armed = '1';
    b.textContent = `Never suggest "${category}"?`;
    setTimeout(() => { b.dataset.armed = ''; b.textContent = 'Not my field'; }, 5000);
    return;
  }
  const r = await api('/api/exclusions', {
    method: 'POST', body: JSON.stringify({ category }),
  });
  toast(`"${r.category}" will not be suggested again. Nothing was edited; restore it any time.`);
  return drawQueue();
};

clickById['exclude-word-btn'] = async () => {
  const word = el('#exclude-word').value.trim();
  if (!word) return toast('Type one word first.', true);
  if (/\s/.test(word)) return toast('One word only. A whole category is excluded from its row.', true);
  await api('/api/exclusions', { method: 'POST', body: JSON.stringify({ category: word }) });
  el('#exclude-word').value = '';
  toast(`Categories that hold "${word}" will not be suggested. Nothing was edited.`);
  return drawQueue();
};

click.restore = async (category) => {
  await api(`/api/exclusions/${encodeURIComponent(category)}`, { method: 'DELETE' });
  toast(`"${category}" is back in the mix, with your triage untouched.`);
  return drawQueue();
};

changeById['q-tier'] = () => drawQueue();
