/* Friday: what moved, and what quietly stopped.

   Redesign 05 (2026-12-19): a period switch (7, 14 or 28 days), What moved as
   three cards with the change against the period before, What is stuck as a
   table grouped by firm, and Next week: up to three suggestions, each a box
   that turns it into a task. That box is this screen's one write. */

import { api, el, esc, state, tierChip, toast } from '../core.js';
import { change, click } from '../actions.js';

/* A review answers "what happened this week". The count is the answer; the
   rows are the evidence, and evidence past a point is just scroll.

   Measured 2026-09-26: the day 505 recruiters were promoted, this screen put
   all 505 names on it and the page came out 21,504px tall — roughly twenty
   screens, of which about nineteen were one list. The two things the screen
   exists to say, what moved and what is stuck, were at the top and then buried.

   Eight is enough to see WHAT arrived without the list becoming the page. The
   heading keeps the full number, so nothing is hidden — only deferred to the
   screen that is actually a list. */
const CAP = 8;

// A group renders even when empty. "Nothing stuck" and "we did not check" look
// identical if the section just disappears, and only one of them is good news.
//
// `more` is {view, label}: where the full list lives. Omit it and the extra
// rows are simply counted — better than a link to nowhere.
// `act` is {view, label}: where to go when the group is empty because nothing
// has been done yet. Good-news empties ("nothing overdue") take none.
function reviewGroup(title, rows, line, emptyLine, more, act) {
  const shown = rows.slice(0, CAP);
  const rest = rows.length - shown.length;
  const moreLine = rest > 0
    ? `<p class="meta more">+ ${rest} more${more
        ? ` — <button class="ghost" data-view="${esc(more.view)}">${esc(more.label)}</button>`
        : ''}</p>`
    : '';
  return `<div class="group">
    <h3>${esc(title)} <span class="n">${rows.length}</span></h3>
    ${rows.length ? `<ul>${shown.map((r) => `<li>${line(r)}</li>`).join('')}</ul>${moreLine}`
                  : `<p class="empty">${esc(emptyLine)}${act
                      ? ` <button class="ghost" data-view="${esc(act.view)}">${esc(act.label)}</button>`
                      : ''}</p>`}</div>`;
}

let days = 7;
const PERIODS = [[7, 'Last 7 days'], [14, 'Last 14 days'], [28, 'Last 4 weeks']];
const nextMonday = () => {
  const d = new Date();
  d.setDate(d.getDate() + ((8 - d.getDay()) % 7 || 7));
  return d.toLocaleDateString('en-CA');
};

function movedCard(label, now, before, act) {
  const delta = now - before;
  return `<div class="stat-card"><span>${label}</span><b>${now}</b>
    <small>${delta === 0 ? 'same as the period before' : `${delta > 0 ? '+' : ''}${delta} on the period before`}</small>
    <button class="link-btn" data-goview="${act[0]}">${act[1]}</button></div>`;
}

/* Overdue tasks gathered under their firm: one row a firm, its oldest task. */
function stuckTable(r) {
  const by = new Map();
  for (const x of r.stuck.overdue) {
    const g = by.get(x.company_id) || { ...x, n: 0, late: -1 };
    g.n += 1;
    if ((x.days_late || 0) > g.late) { g.late = Math.round(x.days_late || 0); g.kind = x.kind; }
    by.set(x.company_id, g);
  }
  const rows = [...by.values()].sort((a, b) => b.late - a.late);
  return rows.length ? `<div class="scroll"><table class="stuck-table">
    <thead><tr><th>Firm</th><th>Oldest overdue</th><th>Days late</th><th>Open tasks</th><th></th></tr></thead>
    <tbody>${rows.map((g) => `<tr><th scope="row">${tierChip(g.tier)} ${esc(g.company)}</th>
      <td>${esc(r.kinds[g.kind] || g.kind)}</td><td class="bad num">${g.late}</td><td class="num">${g.n}</td>
      <td><button class="link-btn" data-goview="today">Open on Today</button></td></tr>`).join('')}</tbody></table></div>`
    : '<p class="empty">Nothing overdue.</p>';
}

/* Up to three things for next week, from the stuck lists: a firm in play with
   nobody named needs a recruiter found; a firm started and never touched needs
   its application sent. Ticking one adds that task for next Monday. */
function suggestions(r) {
  const s = [
    ...r.stuck.no_recruiter.map((c) => ({ id: c.id, kind: 'research', say: `Find a named recruiter at ${c.name}` })),
    ...r.stuck.never_touched.map((c) => ({ id: c.id, kind: 'apply', say: `Apply at ${c.name}` })),
  ];
  const seen = new Set();
  return s.filter((x) => !seen.has(x.id) && seen.add(x.id)).slice(0, 3);
}

export async function drawReview() {
  const [r, wide] = await Promise.all([api(`/api/review?days=${days}`), api(`/api/review?days=${days * 2}`)]);
  const n = (x, k) => x.moved[k].length;
  el('#review-seg').innerHTML = PERIODS.map(([d, label]) =>
    `<button data-reviewdays="${d}" aria-pressed="${d === days}">${label}</button>`).join('');
  el('#moved').innerHTML = `<div class="insight-stats review-stats">
    ${movedCard('Tasks finished', n(r, 'tasks_done'), n(wide, 'tasks_done') - n(r, 'tasks_done'), ['today', 'Open Today'])}
    ${movedCard('Companies started', n(r, 'companies_started'), n(wide, 'companies_started') - n(r, 'companies_started'), ['queue', 'Start some on This week'])}
    ${movedCard('Recruiters captured', n(r, 'contacts_added'), n(wide, 'contacts_added') - n(r, 'contacts_added'), ['paste', 'Capture one'])}
  </div>`;

  const whole = (x) => Math.round(x || 0);
  el('#stuck').innerHTML = stuckTable(r)
    + `<h3>Started, nothing ever ticked</h3>${r.stuck.never_touched.length ? `<div class="scroll"><table class="stuck-table">
      <thead><tr><th>Firm</th><th>Open for</th><th></th></tr></thead><tbody>${r.stuck.never_touched.map((c) =>
    `<tr><th scope="row">${tierChip(c.tier)} ${esc(c.name)}</th><td class="bad num">${whole(c.days_open)} days</td>
      <td><button class="link-btn" data-firm="${c.id}">Open the firm</button></td></tr>`).join('')}</tbody></table></div>`
    : '<p class="empty">Every started company has had something finished on it.</p>'}`
    + reviewGroup('In play with no recruiter named', r.stuck.no_recruiter,
      (c) => `${tierChip(c.tier)} ${esc(c.name)} <span class="meta">${esc(c.status)}</span>`,
      'Every company in play has a human attached to it.');

  const sug = suggestions(r);
  el('#next-week').innerHTML = sug.length ? `<div class="me-card"><h3>Next week</h3>
    <p class="meta">Tick one to add it as a task for ${nextMonday()}.</p>
    <ul class="next-list">${sug.map((x) => `<li><label><input type="checkbox" data-commit="${x.id}:${x.kind}">
      ${esc(x.say)}</label></li>`).join('')}</ul></div>` : '';
}

click.reviewdays = (d) => { days = +d; return drawReview(); };

change.commit = async (box) => {
  if (!box.checked) return;
  const [id, kind] = box.dataset.commit.split(':');
  box.disabled = true;
  await api('/api/tasks', { method: 'POST', body: JSON.stringify({ company_id: +id, kind, due: nextMonday() }) });
  toast(`Added for ${nextMonday()}. It is on Today that day.`);
  await state.redraw();
};
