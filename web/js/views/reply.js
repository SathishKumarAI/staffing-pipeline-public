/* Paste their reply: read it, then log it and add the next task in one press.

   Owns: the box drawn in a recruiter's record and in a firm's record, and its
   three buttons.
   Does not own reading the text (src/staffing/replyread.py, through
   POST /api/replies/read) or what a reply does once logged: the server closes
   the waiting follow-up and takes the firm from the recruiter.

   Logging a reply used to be three steps on three screens: a history line, the
   follow-up ticked by hand, a new task. Here it is paste, read, accept. Nothing
   is saved by Read it; the proposal is yours to change first. */

import { api, esc, state, toast } from '../core.js';
import { click } from '../actions.js';
import { drawTimeline } from './timeline.js';

// The steps a reply can lead to. The words are the server's own task labels.
const STEPS = [['call', 'Call with the recruiter'], ['check_in', 'Ask about your submission'],
  ['interview', 'Interview'], ['thank_you', 'Send a thank-you note']];

export const replyBox = (scope, id) => `
  <h3>Their reply</h3>
  <div class="reply-box" data-replybox="${scope}:${id}">
    <textarea rows="3" data-replytext aria-label="Their reply"
      placeholder="Paste what they wrote. Nothing is saved until you press Log it."></textarea>
    <div class="log-form"><button data-replyread="${scope}:${id}">Read it</button></div>
    <div data-replyout></div>
  </div>`;

const boxOf = (b) => b.closest('[data-replybox]');

click.replyread = async (target, b) => {
  const box = boxOf(b);
  const text = box.querySelector('[data-replytext]').value;
  if (!text.trim()) return toast('Paste their reply first.', true);
  const r = await api('/api/replies/read', { method: 'POST', body: JSON.stringify({ text }) });
  const t = r.task;
  box.querySelector('[data-replyout]').innerHTML = `
    ${r.facts.length ? `<p class="meta">It says: ${r.facts.map((f) =>
      `${esc(f.label.toLowerCase())} ${esc(f.value)}`).join(', ')}.</p>` : ''}
    <div class="log-form">
      <select data-replykind aria-label="The next step">
        <option value="">No next step</option>
        ${STEPS.map(([k, label]) =>
          `<option value="${k}"${t && t.kind === k ? ' selected' : ''}>${label}</option>`).join('')}
      </select>
      <input type="date" data-replydue value="${t ? esc(t.due) : ''}" aria-label="The day">
      ${t && t.day_from ? `<span class="meta">read from "${esc(t.day_from)}"</span>`
      : t ? '<span class="meta">no day named, so two days from now</span>' : ''}
      <button class="primary" data-replysave="${target}">Log it</button>
    </div>
    <p class="meta" data-replyfacts="${esc(r.facts.map((f) => `${f.label} ${f.value}`).join('; '))}">
      ${t ? 'Log it saves the reply to the history and adds this step as a task.'
      : 'It names no next step. Log it saves the reply to the history; pick a step above to add one.'}</p>`;
};

click.replysave = async (target, b) => {
  const box = boxOf(b);
  const [scope, id] = target.split(':');
  const text = box.querySelector('[data-replytext]').value.trim();
  /* Two calls: the reply, then the task. If the task is refused the reply is
     already saved, and a second press must not save it again: the server
     would log it twice and close things twice. The saved row's firm is kept
     on the box, and a retry goes straight to the task. */
  let row = box.dataset.logged ? JSON.parse(box.dataset.logged) : null;
  if (!row) {
    // The history keeps the start of it, as a line; the whole text is yours.
    row = await api('/api/interactions', { method: 'POST', body: JSON.stringify({
      [`${scope}_id`]: +id, channel: 'email', direction: 'in',
      body: text.replace(/\s+/g, ' ').slice(0, 300),
    }) });
    box.dataset.logged = JSON.stringify({ company_id: row.company_id });
  }
  const kind = box.querySelector('[data-replykind]').value;
  const due = box.querySelector('[data-replydue]').value;
  let said = 'Reply logged.';
  if (kind && !row.company_id) {
    said = 'Reply logged. No task: this recruiter is at no firm in Companies. Add the firm first.';
  } else if (kind) {
    await api('/api/tasks', { method: 'POST', body: JSON.stringify({
      company_id: row.company_id, kind, ...(due ? { due } : {}),
      ...(scope === 'contact' ? { contact_id: +id } : {}),
      notes: box.querySelector('[data-replyfacts]').dataset.replyfacts,
    }) });
    said = 'Reply logged and the next step added to your tasks.';
  }
  toast(said);
  delete box.dataset.logged;
  box.querySelector('[data-replytext]').value = '';
  box.querySelector('[data-replyout]').innerHTML = '';
  // The history in this same record, then the screen behind it.
  const log = b.closest('dialog')?.querySelector(`[data-log-out="${target}"]`);
  if (log) await drawTimeline(log, scope, +id);
  await state.redraw();
};
