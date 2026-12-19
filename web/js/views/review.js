/* Friday: what moved in the last seven days, and what quietly stopped.

   Read-only. It owns no actions of its own; the only buttons it renders are
   `data-view` ones, which main.js already handles for the whole app. */

import { api, el, esc, tierChip } from '../core.js';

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

export async function drawReview() {
  const r = await api('/api/review');
  const days = (n) => Math.round(n || 0);

  el('#moved').innerHTML =
    reviewGroup('Tasks finished', r.moved.tasks_done,
      (t) => `${tierChip(t.tier)} ${esc(t.company)} — ${esc(r.kinds[t.kind] || t.kind)}
              <span class="meta">${esc(t.done_at)}</span>`,
      'Nothing was finished in the last seven days.', null,
      { view: 'today', label: 'Open Today' })
    + reviewGroup('Companies started', r.moved.companies_started,
      (c) => `${tierChip(c.tier)} ${esc(c.name)} <span class="meta">${esc(c.started_at)}</span>`,
      'No new companies entered the queue.',
      { view: 'companies', label: 'open Companies' },
      { view: 'queue', label: 'Start some on This week' })
    + reviewGroup('Recruiters captured', r.moved.contacts_added,
      (p) => `${esc(p.name)} <span class="meta">${esc(p.company_name || p.company_raw || 'unmatched')}</span>`,
      'No recruiters filed in the last seven days.',
      { view: 'contacts', label: 'open Recruiters' },
      { view: 'paste', label: 'Paste one in' });

  el('#stuck').innerHTML =
    reviewGroup('Overdue', r.stuck.overdue,
      (t) => `${tierChip(t.tier)} ${esc(t.company)} — ${esc(r.kinds[t.kind] || t.kind)}
              <span class="meta warn">${days(t.days_late)} days late</span>`,
      'Nothing overdue.',
      { view: 'today', label: 'open Today' })
    + reviewGroup('Started, nothing ever ticked', r.stuck.never_touched,
      (c) => `${tierChip(c.tier)} ${esc(c.name)}
              <span class="meta warn">open ${days(c.days_open)} days</span>`,
      'Every started company has had something finished on it.')
    + reviewGroup('In play with no recruiter named', r.stuck.no_recruiter,
      (c) => `${tierChip(c.tier)} ${esc(c.name)}
              <span class="meta">${esc(c.status)}</span>`,
      'Every company in play has a human attached to it.');
}
