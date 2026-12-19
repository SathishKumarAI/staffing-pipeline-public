/* What to do now, and who stopped answering.

   Three zones: the count, the work, the silence. The third is the reason this
   screen exists — overdue tasks already appear on the queue, but a firm you
   wrote to eleven days ago that never replied appears on no list at all,
   because there is nothing queued against it. You did your part. */

import { ago, api, daysSince, el, esc, state, tierChip, toast } from '../core.js';
import { changeById, click } from '../actions.js';
import { taskCard } from './taskcard.js';
import { drawPlan } from './plan.js';
import { saveSettings } from '../settings.js';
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
  return `<h3 class="${cls || ''}">${esc(title)}</h3>
          ${firms.map((g, i) => `<details class="firm"
              data-firmkey="${cls || 'today'}:${g[0].company_id}"
              ${isOpen(`${cls || 'today'}:${g[0].company_id}`, cls ? i : 0) ? 'open' : ''}>
            ${firmHead(g)}
            ${g.map((t) => taskCard(t, kinds, { cls, firm: false })).join('')}
          </details>`).join('')}`;
}

const LATE_DAYS = 14;      // past this, a task is not late: it was dropped

/* The four counts. Each is a button to its part of the screen. */
function counts(t) {
  const firms = new Set(t.overdue.map((x) => x.company_id)).size;
  const card = (n, label, note, to, cls = '') => `<button class="stat ${cls} ${n ? '' : 'zero'}"
    data-todaygo="${to}"><b>${n}</b><span>${label}</span><small>${note}</small></button>`;
  return `<div class="stats today-stats">
    ${card(t.overdue.length, 'late', firms ? `across ${firms} firm${firms === 1 ? '' : 's'}` : 'nothing is late', 'today-work', t.overdue.length ? 'warn' : '')}
    ${card(t.today.length, 'due today', t.today.length ? 'do these first' : 'nothing new today', 'today-work')}
    ${card(t.soon.length, 'coming up', 'in the next three days', 'today-soon')}
    ${card(t.quiet.length, 'gone quiet', t.quiet.length ? 'wrote, no answer' : 'nobody is silent', 'today-quiet')}
  </div>`;
}

/* Applications sent since Monday, against a number you set. The count is the
   server's (Apply tasks finished, and jobs first marked applied); the goal is
   a setting (`week_goal`), the same as in Your answers. With no goal it is
   one line and no bar: a bar with no target measures nothing. */
const GOAL_MAX = 99;
const weekGoal = () => state.settings.week_goal || 0;
function goal(week) {
  const want = weekGoal();
  const n = week.applied;
  const s = (k) => (k === 1 ? '' : 's');
  return `<div class="today-goal" title="Since Monday ${esc(week.from)}: Apply tasks finished, and jobs marked applied.">
    <span class="goal-say">${want
    ? `<b>${n}</b> of ${want} application${s(want)} this week${n >= want ? '. Goal met.' : ''}`
    : `<b>${n}</b> application${s(n)} sent this week`}</span>
    ${want ? `<span class="bar-track tall"><span class="bar-fill"
      style="width:${Math.min(100, (n / want) * 100)}%;background:var(--accent)"></span></span>` : ''}
    <label class="meta">Weekly goal <input id="week-goal" type="number" min="0" max="${GOAL_MAX}"
      value="${want || ''}" placeholder="none" aria-label="Applications to send each week"></label>
  </div>`;
}

changeById['week-goal'] = async (input) => {
  const n = input.value.trim() === '' ? 0 : Number(input.value);
  if (!Number.isInteger(n) || n < 0 || n > GOAL_MAX) {
    return toast(`A weekly goal is a whole number from 0 to ${GOAL_MAX}. 0 is no goal.`, true);
  }
  await saveSettings({ week_goal: n });
  toast(n ? `Goal: ${n} a week.` : 'No weekly goal.');
  await state.redraw();
};

/* Today's "Spread the old ones" button. It sits in Your day's bar (plan.js),
   which replaced the one-task Start here bar: the plan's first block is that
   task, so naming it twice broke "say it once". */
function spread(t) {
  const stale = t.overdue.filter((x) => daysSince(x.due_date) > LATE_DAYS);
  return stale.length >= 5 ? `<button class="ghost" data-spread="${stale.map((x) => x.id).join(',')}"
      title="Gives each firm's late tasks a day of its own over the next two weeks, one firm a day. Each firm's history says so.">Spread the ${stale.length} old ones over two weeks</button>` : '';
}

export async function drawToday() {
  const t = await api('/api/today');
  const n = t.overdue.length + t.today.length;

  if (document.querySelector('#today-work details.firm')) remember();
  el('#today-counts').innerHTML = counts(t);
  el('#today-goal').innerHTML = goal(t.week);
  await drawPlan(spread(t));

  el('#today-work').innerHTML =
    block('Late', t.overdue, t.kinds, 'overdue')
    + block('Due today', t.today, t.kinds)
    + (n ? '' : `<p class="empty">Nothing is due.
        <button class="ghost" data-view="queue">Start some on This week</button></p>`);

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

click.todaygo = (id) => el(`#${id}`).scrollIntoView({ block: 'start', behavior: 'smooth' });

/* Opens the firm that holds the task, scrolls to the task, and marks it for a
   moment so the eye lands on the row and not on the card. */
click.todayfirst = (taskId) => {
  const row = document.querySelector(`#today-work [data-done="${taskId}"]`)?.closest('.card');
  if (!row) return;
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
