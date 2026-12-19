/* Journal: a page a day of what got done, and your note on it.

   Owns: the list of days, one day's page, and saving its note when you leave
   the box. Does not own what counts as done (routes/journal.py reads tasks,
   logged contacts and applied jobs, so this page cannot disagree with them).

   Uses the Docs screen's two-column layout (.docs-layout), so the two screens
   that are "a list on the left, a page on the right" look the same.

   Redesign 02 (2026-12-19): a five-week calendar above the days, shaded by how
   much was done; the note first; then one "What happened" timeline with the
   day's four counts as chips. */

import { api, el, esc } from '../core.js';
import { changeById, click } from '../actions.js';

let open = '';            // the day on screen, YYYY-MM-DD

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const streakLine = (n) => (n ? `${plural(n, 'day', 'days')} in a row` : 'No streak yet: do one thing today');

function dayButton(d, today) {
  const bits = [d.done && plural(d.done, 'task', 'tasks'), d.logged && plural(d.logged, 'contact', 'contacts'),
    d.applied && plural(d.applied, 'application', 'applications'),
    d.practised && plural(d.practised, 'answer practised', 'answers practised'), d.note && 'a note'].filter(Boolean);
  return `<button class="ghost${d.day === open ? ' on' : ''}" data-journalday="${esc(d.day)}">
    ${esc(d.day === today ? 'Today' : d.day)}<small class="meta">${esc(bits.join(', '))}</small></button>`;
}

async function showDay(day) {
  open = day;
  const p = await api(`/api/journal/${encodeURIComponent(day)}`);
  // One timeline, in the order the four kinds happen in a day's work.
  const items = [
    ...p.done.map((x) => ['Task', `${esc(p.kinds[x.kind] || x.kind)}: <button class="linklike"
      data-firm="${x.company_id}">${esc(x.company)}</button>`]),
    ...p.logged.map((i) => ['Contact', `${esc(i.direction === 'in' ? 'From' : 'To')}
      ${esc(i.contact || i.company || 'someone')} by ${esc(i.channel)}${i.body ? `: ${esc(i.body.slice(0, 140))}` : ''}`]),
    ...p.applied.map((x) => ['Applied', `${esc(x.title)}${x.company ? ` at ${esc(x.company)}` : ''}`]),
    ...p.practised.map((x) => ['Practised', esc(x.question || x.skill)]),
  ];
  const chip = (label, n) => `<span class="badge day-chip">${label} ${n}</span>`;
  el('#journal-day').innerHTML = `
    <h2>${esc(p.day)}</h2>
    <h3>Your note</h3>
    <textarea id="journal-note" rows="8" maxlength="20000"
      placeholder="What happened, what you learned, what to try next. Saved when you leave the box."
      aria-label="Your note for ${esc(p.day)}">${esc(p.note)}</textarea>
    <p class="meta" id="journal-saved" aria-live="polite">${p.updated_at ? `Saved ${esc(p.updated_at.replace('T', ' '))}` : ''}</p>
    <div class="me-card happened">
      <h3>What happened</h3>
      <p class="day-chips">${chip('Tasks', p.done.length)} ${chip('Contacts', p.logged.length)}
        ${chip('Applied', p.applied.length)} ${chip('Practised', p.practised.length)}</p>
      ${items.length ? `<ul class="timeline">${items.map(([k, line]) =>
    `<li><span class="plan-kind k-${k.toLowerCase()}">${k}</span>${line}</li>`).join('')}</ul>`
    : `<p class="empty">Nothing logged yet that day. Tick a task on Today or log a contact and it
        shows up here. <button class="link-btn" data-goview="today">Go to Today</button></p>`}
    </div>`;
  document.querySelectorAll('#journal-days [data-journalday]').forEach((b) => {
    b.classList.toggle('on', b.dataset.journalday === day);
  });
}

/* Five weeks to today, Monday first, one cell a day, shaded by how much
   happened: tasks, contacts, applications, answers, and a note. */
function calendar(days, today) {
  const by = new Map(days.map((d) => [d.day, d.done + d.logged + d.applied + d.practised + (d.note ? 1 : 0)]));
  const end = new Date(`${today}T12:00:00`);
  const start = new Date(end);       // the Monday four weeks before this week's
  start.setDate(end.getDate() - ((end.getDay() + 6) % 7) - 28);
  const cells = [];
  for (let d = new Date(start); d <= end; d.setDate(d.getDate() + 1)) {
    const iso = d.toLocaleDateString('en-CA');
    const n = by.get(iso) || 0;
    const shade = n === 0 ? 0 : n < 3 ? 1 : n < 6 ? 2 : 3;
    cells.push(`<button class="cal-day s${shade}${iso === open ? ' on' : ''}" data-journalday="${iso}"
      title="${iso}: ${n} thing${n === 1 ? '' : 's'}" aria-label="${iso}, ${n} done"></button>`);
  }
  return `<div class="cal" role="group" aria-label="The last five weeks">${cells.join('')}</div>`;
}

export async function drawJournal() {
  const r = await api('/api/journal');
  const days = r.days.some((d) => d.day === r.today) ? r.days
    : [{ day: r.today, done: 0, logged: 0, applied: 0, practised: 0, note: 0 }, ...r.days];
  if (!open) open = r.today;
  el('#journal-days').innerHTML = `
    <p class="focus-label">${streakLine(r.streak)}</p>
    ${calendar(r.days, r.today)}
    ${days.map((d) => dayButton(d, r.today)).join('')}`;
  await showDay(open);
}

click.journalday = (day) => showDay(day);

changeById['journal-note'] = async (box) => {
  const r = await api(`/api/journal/${encodeURIComponent(open)}`, {
    method: 'PUT', body: JSON.stringify({ note: box.value }),
  });
  // The saved line says it; a toast on every note was the same fact twice.
  await drawJournal();
  el('#journal-saved').textContent = `Saved ${r.updated_at.replace('T', ' ')}`;          // the day's "a note" count and the streak, from the server
};
