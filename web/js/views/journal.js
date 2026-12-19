/* Journal: a page a day of what got done, and your note on it.

   Owns: the list of days, one day's page, and saving its note when you leave
   the box. Does not own what counts as done (routes/journal.py reads tasks,
   logged contacts and applied jobs, so this page cannot disagree with them).

   Uses the Docs screen's two-column layout (.docs-layout), so the two screens
   that are "a list on the left, a page on the right" look the same. */

import { api, el, esc, toast } from '../core.js';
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
  const list = (title, rows, line) => `<h3>${title}</h3>${rows.length
    ? `<ul>${rows.map((x) => `<li>${line(x)}</li>`).join('')}</ul>` : '<p class="empty">Nothing.</p>'}`;
  el('#journal-day').innerHTML = `
    <h2>${esc(p.day)}</h2>
    ${list('Tasks finished', p.done, (t) => `${esc(p.kinds[t.kind] || t.kind)}:
      <button class="linklike" data-firm="${t.company_id}">${esc(t.company)}</button>`)}
    ${list('Contacts logged', p.logged, (i) => `${esc(i.direction === 'in' ? 'From' : 'To')}
      ${esc(i.contact || i.company || 'someone')} by ${esc(i.channel)}${i.body ? `: ${esc(i.body.slice(0, 140))}` : ''}`)}
    ${list('Applied', p.applied, (j) => `${esc(j.title)}${j.company ? ` at ${esc(j.company)}` : ''}`)}
    ${list('Practised', p.practised, (x) => esc(x.question || x.skill))}
    <h3>Your note</h3>
    <textarea id="journal-note" rows="10" maxlength="20000"
      placeholder="What happened, what you learned, what to try next. Saved when you leave the box."
      aria-label="Your note for ${esc(p.day)}">${esc(p.note)}</textarea>
    <p class="meta" id="journal-saved">${p.updated_at ? `Saved ${esc(p.updated_at.replace('T', ' '))}` : ''}</p>`;
  document.querySelectorAll('#journal-days [data-journalday]').forEach((b) => {
    b.classList.toggle('on', b.dataset.journalday === day);
  });
}

export async function drawJournal() {
  const r = await api('/api/journal');
  const days = r.days.some((d) => d.day === r.today) ? r.days
    : [{ day: r.today, done: 0, logged: 0, applied: 0, practised: 0, note: 0 }, ...r.days];
  if (!open) open = r.today;
  el('#journal-days').innerHTML = `
    <p class="focus-label">${streakLine(r.streak)}</p>
    ${days.map((d) => dayButton(d, r.today)).join('')}`;
  await showDay(open);
}

click.journalday = (day) => showDay(day);

changeById['journal-note'] = async (box) => {
  const r = await api(`/api/journal/${encodeURIComponent(open)}`, {
    method: 'PUT', body: JSON.stringify({ note: box.value }),
  });
  el('#journal-saved').textContent = `Saved ${r.updated_at.replace('T', ' ')}`;
  toast('Note saved.');
  await drawJournal();          // the day's "a note" count and the streak, from the server
};
