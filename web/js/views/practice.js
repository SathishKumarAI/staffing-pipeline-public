/* Practice: today's skill and interview question, your answer, and your history.

   Owns: the practice card (today's pair, another question, the answer box and
   Save), the counts, and the list of past answers. Does not own which pair is
   today's (dayplan.practice, the same pair as Your day's practice block) or
   where they come from (routes/plan.py). */

import { api, el, esc, toast } from '../core.js';
import { click } from '../actions.js';

let page = null;
let asking = '';          // the question on the card, which "Another question" changes

function card() {
  const p = page;
  return `
    <div class="stats">
      <div class="stat"><b>${p.this_week}</b><span>${p.this_week === 1 ? 'answer' : 'answers'} this week</span></div>
      <div class="stat"><b>${p.total}</b><span>${p.total === 1 ? 'answer' : 'answers'} in all</span></div>
      <div class="stat ${p.done_today ? '' : 'warn'}"><b>${p.done_today ? 'Done' : 'Not yet'}</b>
        <span>today</span></div>
    </div>
    <div class="practice-card">
      ${p.skill ? `<p><b>Skill:</b> ${esc(p.skill)}. Read up on it, then write one line on where
        you used it or how you would.</p>` : ''}
      <p><b>Question:</b> ${esc(asking)}
        <button class="ghost" data-practicenext="1">Another question</button></p>
      <textarea id="practice-answer" rows="8" maxlength="5000"
        placeholder="Answer as you would out loud. For a story, use Situation, Task, Action, Result."
        aria-label="Your answer"></textarea>
      <div class="paste-actions"><button class="primary" data-practicesave="1">Save this answer</button></div>
    </div>
    ${p.skills.length ? `<p class="meta">Skills your best new roles ask for and your resume does not
      show: ${p.skills.map(esc).join(', ')}.</p>` : ''}
    ${p.by_skill.length ? `<p class="meta">Practised so far: ${p.by_skill.map(([s, n]) =>
    `${esc(s)} ${n}`).join(', ')}.</p>` : ''}`;
}

function history() {
  return page.history.length ? `<ul class="log">${page.history.map((h) => `
    <li class="log-item"><span class="log-when">${esc(h.day)}</span>
      <span class="grow">${esc(h.question || h.skill)}
        <span class="meta">${esc(h.answer.slice(0, 280))}${h.answer.length > 280 ? '…' : ''}</span></span></li>`).join('')}</ul>`
    : '<p class="empty">No answers yet. Write today\'s above.</p>';
}

export async function drawPractice() {
  page = await api('/api/practice');
  asking = page.question;
  el('#practice-today').innerHTML = card();
  el('#practice-history').innerHTML = history();
}

click.practicenext = () => {
  const qs = page.questions;
  if (!qs.length) return;
  asking = qs[(qs.indexOf(asking) + 1) % qs.length];
  const keep = el('#practice-answer').value;
  el('#practice-today').innerHTML = card();
  el('#practice-answer').value = keep;
};

click.practicesave = async () => {
  const answer = el('#practice-answer').value;
  await api('/api/practice', {
    method: 'POST', body: JSON.stringify({ skill: page.skill, question: asking, answer }),
  });
  toast('Answer saved. It counts in the Journal and on this page.');
  await drawPractice();
};
