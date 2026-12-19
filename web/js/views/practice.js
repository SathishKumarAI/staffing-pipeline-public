/* Practice: today's skill and interview question, your answer, and your history.

   Owns: the practice card (today's pair, another question, the answer box and
   Save), the counts, and the list of past answers. Does not own which pair is
   today's (dayplan.practice, the same pair as Your day's practice block) or
   where they come from (routes/plan.py). */

import { api, el, esc, toast } from '../core.js';
import { click } from '../actions.js';

let page = null;
let asking = '';          // the question on the card, which "Another question" changes

/* Redesign 17 (2026-12-19): a status chip, the skill and the question as two
   cards, a STAR helper over the answer box, the missing skills as chips (one
   press makes it today's skill, for this page), and past answers that open. */
const STAR = [['Situation', 'Where and when, in one line'], ['Task', 'What you had to do'],
  ['Action', 'What you did, in your words'], ['Result', 'What changed, with a number if you have one']];

function card() {
  const p = page;
  return `
    <div class="board-head"><span class="badge day-chip ${p.done_today ? 'is-done' : ''}">Today: ${p.done_today ? 'done' : 'not yet'}</span>
      <span class="meta">${p.this_week} ${p.this_week === 1 ? 'answer' : 'answers'} this week, ${p.total} in all</span></div>
    <div class="practice-two">
      <div class="me-card"><h3>Today's skill</h3>
        ${p.skill ? `<p class="practice-skill">${esc(p.skill)}</p>
          <p class="meta">Read up on it, then write one line on where you used it or how you would.</p>
          <button class="link-btn" data-goview="playbook">Find a reading in Library</button>`
    : '<p class="meta">No skill today: your resume holds every skill your best roles ask for.</p>'}</div>
      <div class="me-card"><h3>Today's question</h3>
        <p class="practice-q">${esc(asking)}</p>
        <button class="btn-secondary" data-practicenext="1">Another question</button></div>
    </div>
    <div class="me-card practice-answer">
      <p class="star">${STAR.map(([k, v]) => `<span><b>${k}</b> ${v}</span>`).join('')}</p>
      <textarea id="practice-answer" rows="8" maxlength="5000"
        placeholder="Answer as you would out loud. For a story, use Situation, Task, Action, Result."
        aria-label="Your answer"></textarea>
      <div class="paste-actions"><button class="btn-primary" data-practicesave="1">Save this answer</button></div>
    </div>
    ${p.skills.length ? `<h3>Skills your best roles ask for and your resume does not show</h3>
      <div class="chips">${p.skills.map((s) => `<button class="chip" data-practiceskill="${esc(s)}"
        aria-pressed="${s === p.skill}">${esc(s)}</button>`).join('')}</div>` : ''}
    ${p.by_skill.length ? `<p class="meta">Practised so far: ${p.by_skill.map(([s, n]) =>
    `${esc(s)} ${n}`).join(', ')}.</p>` : ''}`;
}

function history() {
  return page.history.length ? `<div class="answers">${page.history.map((h) => `
    <details class="answer"><summary><span class="num meta">${esc(h.day)}</span>
      <span>${esc(h.question || h.skill)}</span></summary>
      <p class="answer-text">${esc(h.answer)}</p></details>`).join('')}</div>`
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

/* A chip makes that skill today's, here, so the answer is saved under it. */
click.practiceskill = (skill) => {
  const keep = el('#practice-answer').value;
  page.skill = skill;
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
