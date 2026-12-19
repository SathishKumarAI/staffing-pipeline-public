/* One task, as a card. Rendered by Today and by This week.

   It was written twice, once in each of those files, and the two copies had
   quietly diverged: the queue prefixed "overdue · " to the date and Today did
   not. That is the trap this repo has paid for before — markup that looks
   duplicated, is not quite, and loses a line when someone merges it. So the two
   things that actually differ are arguments, not assumptions:

     cls   the row's own class — the queue works it out from its overdue list,
           Today from which block it is rendering
     due   what the date cell says. The queue says "overdue · 2026-08-18"; Today
           puts overdue tasks under a heading instead and says just the date
     firm  whether the card names its company. True for the queue, which is one
           flat list where every row must stand alone. False on Today, which
           groups by firm and puts the chip, the name, the category and the two
           links in one heading above the group — so repeating them on each card
           would be saying the same thing three times per firm.

   Everything else — the Draft button, the panel it opens into, Done, the date
   cell — is one copy, and stays one copy. This file exists because it was two
   that had silently diverged on the date cell; anything that differs between
   the screens arrives as an argument above, never as a second version. */

import { avatar, daysSince, esc, tierChip } from '../core.js';
import { DRAFTABLE, draftKinds } from './drafts.js';

// Under the date: how late, or how soon. The date alone made you subtract.
const late = (d) => {
  const n = daysSince(d);
  if (Number.isNaN(n)) return '';
  const days = `${Math.abs(n)} day${Math.abs(n) === 1 ? '' : 's'}`;
  return n === 0 ? 'due today' : n > 0 ? `${days} late` : `due in ${days}`;
};

/* A task's note. One made from a role is "title  https://..."; the address
   becomes a link, and only an http(s) one, so a note can never run script. */
const note = (text) => {
  const m = text.match(/^(.*?)\s+(https?:\/\/\S+)$/);
  return m ? `${esc(m[1])} <a href="${esc(m[2])}" target="_blank" rel="noopener noreferrer">open the post</a>`
    : esc(text);
};

export const taskCard = (t, kinds, { cls = '', due, firm = true } = {}) => {
  // Grouped, the only per-task line left is who at the firm it is about, and
  // most tasks have nobody attached yet. An empty meta div still takes its
  // line-height, so it is not rendered at all rather than rendered blank.
  const meta = firm
    ? `${esc(t.contact_name || t.category || '')}
       ${t.linkedin ? `· <a href="${esc(t.linkedin)}" target="_blank">LinkedIn</a>` : ''}
       ${t.website ? `· <a href="${esc(t.website)}" target="_blank">site</a>` : ''}`
    : (t.contact_name
      ? `<span class="person">${avatar(t.contact_name)}<span>${esc(t.contact_name)}</span></span>`
      : '');
  return `
  <div class="card ${cls}">
    <!-- Ticking is Done (redesign 01): one decision, one control. It keeps
         data-done so Today's "Go to it" still finds the row. -->
    <input type="checkbox" class="done-box" data-done="${t.id}"
      aria-label="Done: ${esc(kinds[t.kind] || t.kind)}${firm ? ` at ${esc(t.company)}` : ''}">
    ${firm ? tierChip(t.tier) : ''}
    <div class="grow">
      <div class="name">${firm ? `${esc(t.company)} — ` : ''}${esc(kinds[t.kind] || t.kind)}</div>
      ${meta.trim() ? `<div class="meta">${meta}</div>` : ''}
      ${t.notes ? `<div class="meta task-note">${note(t.notes)}</div>` : ''}
    </div>
    <div class="due">${due ?? esc(t.due_date)}<small>${late(t.due_date)}</small></div>
    ${DRAFTABLE[t.kind]
      ? `<button data-draft="${t.id}" data-kinds="${draftKinds(t)}" class="ghost">Draft ▸</button>`
      : ''}
    <!-- Putting it off is a decision, and this writes it down: the date moves
         and the firm's history says so. A select, so it works from the
         keyboard; the options are the four waits that are honest. -->
    <select class="chip" data-snooze="${t.id}" aria-label="Put this task off" title="Put this task off">
      <option value="">Snooze</option>
      <option value="1">Tomorrow</option>
      <option value="3">In 3 days</option>
      <option value="7">In a week</option>
      <option value="14">In 2 weeks</option>
    </select>
  </div>
  ${DRAFTABLE[t.kind] ? `<div class="drafts" data-drafts="${t.id}" hidden></div>` : ''}`;
};
