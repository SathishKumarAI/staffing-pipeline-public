/* The draft panel that opens under a task, and the copy button on it.

   Its own file rather than part of the queue: the same panel hangs off any task
   that has words to write, wherever that task is listed. */

import { api, esc, toast } from '../core.js';
import { click } from '../actions.js';

// Which drafts a task kind can have. Outreach gets both because they are two
// separate sends: the connection request, then the message once it is accepted.
export const DRAFTABLE = { outreach: 'email,connect,message', follow_up: 'follow_up',
  keep_warm: 'keep_warm' };

/* The drafts worth showing for THIS task. A recruiter with an address and no
   profile gets the email alone; one with a profile and no address gets the two
   LinkedIn notes; with both, or with nobody named yet, all three. */
export function draftKinds(t) {
  if (t.kind !== 'outreach') return DRAFTABLE[t.kind];
  if (t.contact_email && !t.profile_url) return 'email';
  if (t.profile_url && !t.contact_email) return 'connect,message';
  return DRAFTABLE.outreach;
}

const DRAFT_TITLE = { email: 'Email. Use this when you have their address',
                      connect: 'Connection note (optional — plain requests are accepted more often)',
                      message: 'First message — send after they accept',
                      follow_up: 'The one follow-up. There is no second.',
                      keep_warm: 'A short note to someone who answered you once' };

export function draftPanel(d, i) {
  // Two different problems: past LinkedIn's hard ceiling it will not send, and
  // outside 120-180 it sends but does worse. Both are the writer's call to fix,
  // so the count is coloured rather than the text truncated.
  const bad = d.limit && d.chars > d.limit;
  const long = d.sweet_spot === false;
  return `
    <div class="draft">
      <div class="draft-head">
        <strong>${esc(DRAFT_TITLE[d.kind] || d.kind)}</strong>
        <span class="meta ${bad ? 'over' : long ? 'warn' : ''}">${d.chars} chars${d.limit ? ` / ${d.limit}` : ''} · ${d.words} words${long && !bad ? ' · outside 120-180' : ''}</span>
        <button data-copy="${d.kind}" class="ghost">Copy</button>
      </div>
      ${d.subject ? `<p class="draft-subject"><b>Subject:</b> <span>${esc(d.subject)}</span>
        <button class="ghost" data-copysubject>Copy subject</button></p>` : ''}
      <textarea rows="4" data-text="${d.kind}">${esc(d.text)}</textarea>
      ${(d.pinned || []).length && !i ? `<p class="draft-pinned">You pinned:
        ${d.pinned.map((p) => `<a href="${esc(p.source_url)}" target="_blank"
          rel="noreferrer">${esc(p.title)}</a>${p.published_at
          ? ` <span class="meta">${esc(p.published_at)}</span>` : ''}`).join(' · ')}
        <span class="meta">— open it and write the line yourself. Nothing is pasted
        in for you: a headline you did not read is a fact you cannot defend to the
        person who lived it.</span></p>` : ''}
      ${d.missing.length ? `<p class="draft-missing">Blank on purpose — not saved yet:
        <strong>${d.missing.map(esc).join(', ')}</strong>. Fill them in My materials rather
        than typing them here, or the answer drifts between firms.</p>` : ''}
      ${d.tier_note && !i ? `<p class="draft-tier">${esc(d.tier_note)}</p>` : ''}
      <ul class="draft-why">${d.why.map((w) => `<li>${esc(w)}</li>`).join('')}</ul>
    </div>`;
}

click.draft = async (taskId, b) => {
  /* The panel belonging to THIS button. A bare
     `document.querySelector('[data-drafts="3"]')` returns whichever section
     sits higher in index.html, and Today and This week list the same task — so
     once you had visited both, Draft on This week opened Today's hidden panel
     and the click read as dead. Reproduced 2026-09-25: task 3, panel opened in
     `view-today`, `view-queue` still hidden. The History and Signal panels were
     fixed for this in branch 2; this one was missed. */
  // A dialog is a boundary too: the firm's record draws the same task card.
  const box = (b.closest('dialog, section') || document).querySelector(`[data-drafts="${taskId}"]`);
  if (!box.hidden) { box.hidden = true; b.textContent = 'Draft ▸'; return; }
  const kinds = b.dataset.kinds.split(',');
  const drafts = await Promise.all(kinds.map((k) => api(`/api/tasks/${taskId}/draft?kind=${k}`)));
  box.innerHTML = drafts.map(draftPanel).join('');
  box.hidden = false;
  b.textContent = 'Draft ▾';
};

click.copysubject = async (_, b) => {
  await navigator.clipboard.writeText(b.closest('.draft-subject').querySelector('span').textContent);
  toast('Subject copied.');
};

click.copy = async (kind, b) => {
  // copy the textarea, not the draft: the guidance is to cut it before you
  // send, and an edit you cannot copy is an edit you will not make
  const box = b.closest('.draft').querySelector(`[data-text="${kind}"]`);
  await navigator.clipboard.writeText(box.value.trim());
  toast('Copied. Read it once more before you send it.');
};
