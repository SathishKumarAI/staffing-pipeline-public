/* What to do now, and who stopped answering.

   Redesign 01 (2026-12-19): the actions, four stat cards, Your day beside the
   work, and the work in four segments (Late, Today, Coming up, Gone quiet).

   Three kinds of thing: the count, the work, the silence. The third is the reason this
   screen exists — overdue tasks already appear on the queue, but a firm you
   wrote to eleven days ago that never replied appears on no list at all,
   because there is nothing queued against it. You did your part. */

import { ago, api, daysSince, el, esc, state, tierChip, toast } from '../core.js';
import { click } from '../actions.js';
import { taskCard } from './taskcard.js';
import { drawPlan } from './plan.js';
import './research.js';        // registers the Signal panel's actions

/* Tasks in the order the API gave them, gathered under the firm they belong to.

   A firm in play carries three tasks — research, apply, outreach — so the seven
   firms currently open produced 21 full-width rows, each repeating the firm's
   name, its category and the same two links: 21 category strings and 42 links
   for seven firms, all dated within a day of each other. That is the same fact
   at the wrong altitude. You do not decide to "do task 14"; you decide to pick
   up a firm.

   Grouped by company_id, never by name — an id is what the row is keyed on,
   and it cannot be made ambiguous later by two firms with a similar name.

   Insertion order is preserved, so the firm with the oldest due task still
   comes first and within a firm the tasks stay in due order. The API's ordering
   is unchanged and nothing is filtered: every task that was on this screen is
   still on it, under a heading. */
function groupByFirm(tasks) {
  const order = [];
  const by = new Map();
  for (const t of tasks) {
    if (!by.has(t.company_id)) { by.set(t.company_id, []); order.push(t.company_id); }
    by.get(t.company_id).push(t);
  }
  return order.map((id) => by.get(id));
}

/* Said once per firm instead of once per task: the chip, the name, the category
   and the two links. Read off the group's first task — every task in the group
   is the same company row, so any of them carries the same values. */
/* The right end of the head sums the group up, so a firm can be weighed
   without reading its rows: how many tasks, and how late the oldest is. The
   oldest is the first, because the API sends them oldest first. */
function firmHead(g) {
  const t = g[0];
  const late = daysSince(t.due_date);
  return `<summary class="firm-head">
    ${tierChip(t.tier)}
    <button class="name-btn firm-name" data-firm="${t.company_id}"
      title="Open ${esc(t.company)}'s record">${esc(t.company)}</button>
    <span class="meta">${esc(t.category || '')}
      ${t.linkedin ? `· <a href="${esc(t.linkedin)}" target="_blank">LinkedIn</a>` : ''}
      ${t.website ? `· <a href="${esc(t.website)}" target="_blank">site</a>` : ''}</span>
    <span class="firm-n">${g.length} task${g.length === 1 ? '' : 's'}${late > 0
      ? `, oldest ${late} day${late === 1 ? '' : 's'} late` : ''}</span>
  </summary>`;
}

/* Which firms are unfolded. Eight firms with three tasks each were twenty-four
   rows before the first decision; folded, they are eight lines. The first two
   start open, and what you open or close stays that way through a redraw
   (ticking Done redraws the screen). */
let opened = null;
// Keyed by block and firm: one firm can have a late task and one due today,
// and is then on the screen twice. Keyed by firm alone, opening one opened both.
const isOpen = (key, i) => (opened ? opened.has(key) : i < 2);
function remember() {
  opened = new Set([...document.querySelectorAll('#today-work details.firm[open]')]
    .map((d) => d.dataset.firmkey));
}

function block(title, tasks, kinds, cls, emptyLine) {
  if (!tasks.length) return emptyLine ? `<p class="empty">${esc(emptyLine)}</p>` : '';
  const firms = groupByFirm(tasks);
  // No "overdue ·" on the date here: this screen groups by when, so the heading
  // above the card has already said it. The queue is one flat list and cannot.
  //
  // Both counts, because they answer different questions: the task count is
  // what the top bar and every other screen report, and the firm count is what
  // you are actually deciding between this morning.
  // A name and no number: the count cards above already say how many and
  // across how many firms, and said twice it is one fact read as two.
  return `${title ? `<h3 class="${cls || ''}">${esc(title)}</h3>` : ''}
          ${firms.map((g, i) => `<details class="firm"
              data-firmkey="${cls || 'today'}:${g[0].company_id}"
              ${isOpen(`${cls || 'today'}:${g[0].company_id}`, cls ? i : 0) ? 'open' : ''}>
            ${firmHead(g)}
            ${g.map((t) => taskCard(t, kinds, { cls, firm: false })).join('')}
          </details>`).join('')}`;
}

const LATE_DAYS = 14;      // past this, a task is not late: it was dropped

/* The four stat cards. Overdue, late and quiet each open their segment; the
   applications card is the week against the goal you set on Settings. */
const s = (k) => (k === 1 ? '' : 's');
function counts(t) {
  const firms = new Set(t.overdue.map((x) => x.company_id)).size;
  const want = state.settings.week_goal || 0;
  const card = (n, label, note, seg, cls = '') => `<button class="stat-card ${cls}"
    data-todayseg="${seg}"><span>${label}</span><b>${n}</b><small>${note}</small></button>`;
  return `<div class="today-stats">
    ${card(t.overdue.length, 'Overdue', firms ? `across ${firms} firm${s(firms)}` : 'nothing is late', 'late', t.overdue.length ? 'is-red' : '')}
    <div class="stat-card" title="Since Monday ${esc(t.week.from)}: Apply tasks finished, and jobs marked applied.">
      <span>Applications this week</span><b>${t.week.applied}<em> / ${want || 'no goal'}</em></b>
      ${want ? `<span class="bar-track"><span class="bar-fill" style="width:${Math.min(100, (t.week.applied / want) * 100)}%"></span></span>`
    : '<button class="link-btn" data-goview="settings">Set a weekly goal</button>'}</div>
    ${card(t.soon.length, 'Coming up', 'in the next three days', 'soon')}
    ${card(t.quiet.length, 'Gone quiet', t.quiet.length ? 'wrote, no answer' : 'nobody is silent', 'quiet')}
  </div>`;
}

/* Today's "Spread the old ones" button. It sits in Your day's bar (plan.js),
   which replaced the one-task Start here bar: the plan's first block is that
   task, so naming it twice broke "say it once". */
function spread(t) {
  const stale = t.overdue.filter((x) => daysSince(x.due_date) > LATE_DAYS);
  return stale.length >= 5 ? `<button class="btn-secondary" data-spread="${stale.map((x) => x.id).join(',')}"
      title="Gives each firm's late tasks a day of its own over the next two weeks, one firm a day. Each firm's history says so.">Spread ${stale.length} overdue over 2 weeks</button>` : '';
}

/* Which segment of the work is showing. Kept across redraws (Done redraws). */
let seg = null;
const SEGS = [['late', 'Late', 'overdue'], ['today', 'Today', 'today'], ['soon', 'Coming up', 'soon'],
  ['quiet', 'Gone quiet', 'quiet']];
function showSeg(name) {
  seg = name;
  document.querySelectorAll('#today-seg button').forEach((b) =>
    b.setAttribute('aria-pressed', String(b.dataset.todayseg === name)));
  document.querySelectorAll('#view-today [data-pane]').forEach((p) => {
    p.hidden = !p.dataset.pane.split(' ').includes(name);
  });
  document.querySelectorAll('#today-work [data-part]').forEach((p) => { p.hidden = p.dataset.part !== name; });
}

export async function drawToday() {
  const t = await api('/api/today');
  const n = t.overdue.length + t.today.length;

  if (document.querySelector('#today-work details.firm')) remember();
  el('#today-actions').innerHTML = `${spread(t)}
    <button class="btn-primary" data-startday="1">Start my day</button>`;
  el('#today-counts').innerHTML = counts(t);
  await drawPlan();

  el('#today-seg').innerHTML = SEGS.map(([k, name, list]) =>
    `<button data-todayseg="${k}">${name} <span class="num">${t[list].length}</span></button>`).join('');
  const nothing = `<p class="empty">Nothing is due.
        <button class="ghost" data-goview="queue">Start some on This week</button></p>`;
  el('#today-work').innerHTML =
    `<div data-part="late">${block('', t.overdue, t.kinds, 'overdue') || (n ? '<p class="empty">Nothing is late.</p>' : nothing)}</div>
     <div data-part="today">${block('', t.today, t.kinds) || (n ? '<p class="empty">Nothing new is due today.</p>' : nothing)}</div>`;

  /* Not due yet, so not in the main column and not a full card: a line each,
     the firm's name opening its record, where Draft, Later and Done all are.
     It used to be a third group under the work, below everything overdue,
     which on a normal day is below the fold. */
  el('#today-soon').innerHTML = t.soon.length
    ? `<ul class="log">${t.soon.map((s) => `
        <li class="log-item">
          ${tierChip(s.tier)}
          <span class="grow"><button class="name-btn" data-firm="${s.company_id}"
              title="Open ${esc(s.company)}'s record">${esc(s.company)}</button>
            <span class="meta">${esc(t.kinds[s.kind] || s.kind)}</span></span>
          <span class="log-when" title="${esc(s.due_date)}">${esc(ago(s.due_date))}</span>
        </li>`).join('')}</ul>`
    : '<p class="empty">Nothing else is due in the next three days.</p>';

  // Rendered even when empty: "nobody has gone quiet" and "we did not check"
  // must not look the same, and only one of them is good news.
  el('#today-quiet').innerHTML = t.quiet.length
    ? `<ul class="log">${t.quiet.map((c) => `
        <li class="log-item">
          ${tierChip(c.tier)}
          <span class="grow">${esc(c.name)}
            <span class="meta">${esc(c.status)}</span></span>
          <span class="meta warn">no reply in ${c.quiet_days} days</span>
          <button data-log="company:${c.id}" class="ghost">History ▸</button>
          <!-- Signal belongs here more than anywhere else in the app: this is
               the list of firms you are about to write to a second time, and a
               reason to write is exactly what the panel is for. -->
          <button data-signal="${c.id}" class="ghost">Signal ▸</button>
          <!-- The way off this list when they never answer: the firm is
               closed, and its open tasks with it. -->
          <button data-closefirm="${c.id}" class="ghost"
            title="Close this firm. It leaves this list and its open tasks are closed.">Close</button>
        </li>
        <li class="log-panel" data-log-out="company:${c.id}" hidden></li>
        <li class="log-panel" data-signal-out="company:${c.id}" hidden></li>`).join('')}</ul>`
    : `<p class="empty">Nobody is waiting on you — every firm you wrote to has
       either answered or was written to inside the last ${t.quiet_days} days.</p>`;
  showSeg(seg || (t.overdue.length ? 'late' : 'today'));
}

// "Done" is registered once, in queue.js, and redraws whichever view is on
// screen through `state.redraw`. A second handler here would be two places to
// fix the day the follow-up rule changes.

/* Two presses, like every action that changes what you are shown from now on. */
click.closefirm = async (id, b) => {
  if (b.dataset.armed !== '1') {
    b.dataset.armed = '1';
    b.textContent = 'Close this firm?';
    setTimeout(() => { b.dataset.armed = ''; b.textContent = 'Close'; }, 5000);
    return;
  }
  await api(`/api/companies/${id}`, { method: 'PATCH', body: JSON.stringify({ status: 'Closed' }) });
  toast('Closed. Reopen it any time from its stage on the Board or in its record.');
  await state.redraw();
};

click.todayseg = (name) => showSeg(name);

/* Start my day: to the block for now, or the first one, and mark it. */
click.startday = () => {
  const b = el('#today-focus .plan-now') || el('#today-focus .plan li');
  if (!b) return toast('Nothing is planned today.');
  b.scrollIntoView({ block: 'center', behavior: 'smooth' });
  b.classList.add('pointed');
  setTimeout(() => b.classList.remove('pointed'), 2200);
};

/* Opens the firm that holds the task, scrolls to the task, and marks it for a
   moment so the eye lands on the row and not on the card. */
click.todayfirst = (taskId) => {
  const row = document.querySelector(`#today-work [data-done="${taskId}"]`)?.closest('.card');
  if (!row) return;
  showSeg(row.closest('[data-part]')?.dataset.part || 'late');
  row.closest('details').open = true;
  row.scrollIntoView({ block: 'center', behavior: 'smooth' });
  row.classList.add('pointed');
  setTimeout(() => row.classList.remove('pointed'), 2200);
};

/* A list where everything is four months late says nothing. This gives each
   firm a day of its own, one firm a day from tomorrow, so tomorrow has one
   firm's tasks and not all of them. It is the Later button pressed for you:
   the same route, and each firm's history records it. Two presses. */
click.spread = async (ids, b) => {
  if (b.dataset.armed !== '1') {
    b.dataset.armed = '1';
    b.dataset.label = b.textContent;
    b.textContent = 'Move them? Press again';
    setTimeout(() => { b.dataset.armed = ''; b.textContent = b.dataset.label; }, 5000);
    return;
  }
  const t = await api('/api/today');
  const wanted = new Set(ids.split(',').map(Number));
  const firms = [...new Set(t.overdue.filter((x) => wanted.has(x.id)).map((x) => x.company_id))];
  let moved = 0;
  for (const x of t.overdue.filter((y) => wanted.has(y.id))) {
    const d = new Date();
    d.setDate(d.getDate() + 1 + Math.min(firms.indexOf(x.company_id), 13));
    await api(`/api/tasks/${x.id}/snooze`, {
      method: 'POST', body: JSON.stringify({ until: d.toLocaleDateString('en-CA') }),
    });
    moved += 1;
  }
  toast(`${moved} tasks moved: one firm a day, starting tomorrow.`);
  await state.redraw();
};
