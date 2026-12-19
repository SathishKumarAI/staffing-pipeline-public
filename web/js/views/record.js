/* One recruiter, in one place: who they are, every way to reach them, and
   everything that has passed between you.

   On the table those are three panels under a row, opened one at a time by
   three icons, and reading a person means opening all three and scrolling
   between them. Attio and LinkedIn Recruiter both answer "tell me about this
   person" with a panel over the list; this is that panel.

   It draws nothing of its own. The contact points are points.js, the history
   is timeline.js, and the facts come from the row the table already holds, so
   the record cannot say something the table does not.

   A modal <dialog>, on purpose. While it is open the page behind is inert, so
   the row's own History and Edit buttons cannot be pressed: the row and the
   record can hold a panel for the same person, and two live panels for one
   person is the "opened the other view's copy" trap this repo has paid for
   three times. Esc and the backdrop close it.

   It lives inside the Recruiters <section>, which keeps every panel in it
   inside the boundary the handlers look within. */

import { ago, api, avatar, copyable, el, esc, state, tierChip, toast } from '../core.js';
import { noteRecent } from '../recents.js';
import { change, click } from '../actions.js';
import { drawPoints } from './points.js';
import { drawTimeline } from './timeline.js';
import { replyBox } from './reply.js';
import './research.js';        // registers the Signal panel's actions

let current = null;      // the id on show, or null

export const openRecordId = () => current;

const fact = (label, html) => (html ? `<dt>${label}</dt><dd>${html}</dd>` : '');
const link = (url, text) => (url
  ? `<a href="${esc(url)}" target="_blank" rel="noreferrer">${esc(text)}</a>` : '');

export async function showRecord(c) {
  if (!c) return;
  const d = el('#c-record');
  current = c.id;
  noteRecent(c);
  const firm = c.company_name
    ? `${tierChip(c.tier)} ${esc(c.company_name)}`
    : c.company_raw ? `<span class="unverified">unmatched: ${esc(c.company_raw)}</span>
      <button class="ghost" data-addfirm="${c.id}" data-firmname="${esc(c.company_raw)}"
        title="Adds this firm to Companies and puts this recruiter at it">Add this firm</button>` : '';
  /* Into the body, never the dialog itself. toast() moves the toast element
     inside an open dialog so it is not painted underneath, and rewriting the
     dialog's own innerHTML deleted it: the next toast threw on null. */
  const body = el('#c-record-body');
  body.innerHTML = `
    <header class="record-head">
      ${avatar(c.name)}
      <div class="grow">
        <h3>${esc(c.name)}</h3>
        ${c.title ? `<p>${esc(c.title)}</p>` : ''}
        ${firm ? `<p>${firm}</p>` : ''}
        <!-- What they are to you. Most are recruiters; a hiring manager or
             someone who can refer you is worth telling apart. -->
        <p><select class="chip ${c.kind && c.kind !== 'recruiter' ? 'on' : ''}"
          data-contactkind="${c.id}" aria-label="What this person is to you">${KINDS.map(([k, label]) =>
            `<option value="${k}"${(c.kind || 'recruiter') === k ? ' selected' : ''}>${label}</option>`).join('')}
        </select></p>
      </div>
      <button class="icon-btn" data-recordclose title="Close" aria-label="Close">×</button>
    </header>
    ${c.dropped_at ? `<p class="gap-list">Dropped ${esc(c.dropped_at)}. Everything
      about them is kept, and Restore on the list puts them back.</p>` : ''}
    <dl class="record-facts">
      ${fact('Email', copyable(c.email))}
      ${fact('Phone', copyable(c.phone))}
      ${fact('Booking', link(c.scheduling_link, 'their booking link'))}
      ${fact('LinkedIn', link(c.profile_url, 'profile'))}
      ${fact('Where', esc(c.location))}
      ${fact('Notes', esc(c.notes))}
      ${fact('Source', esc(c.source))}
      ${fact('Captured', `${esc(c.created_at)} <span class="meta">${esc(ago(c.created_at))}</span>`)}
    </dl>
    ${c.email || c.phone ? '' : `<p class="empty">No address and no number on
      file. Add one below, or use Edit on the list.</p>`}
    <div class="points" data-points="${c.id}"></div>
    ${replyBox('contact', c.id)}
    <h3>History</h3>
    <div data-log-out="contact:${c.id}"></div>
    <!-- For someone who wrote back once, the app adds one keep-in-touch task
         after a long silence. This is the switch for this one person. -->
    <p class="meta">${c.last_contact ? `Last contact ${esc(ago(c.last_contact))}, ${
      c.last_direction === 'in' ? 'they wrote' : 'you wrote'}. ` : 'No contact logged. '}
      <button class="ghost" data-keepwarm="${c.id}" data-on="${c.keep_warm_off ? 1 : 0}">${
        c.keep_warm_off ? 'Keep-in-touch tasks are off. Turn on' : 'Stop keep-in-touch tasks'}</button></p>
    <h3>Signal</h3>
    <!-- Behind a button, never drawn on open: it is the one part of a record
         that reaches the open web, and that stays one person per click. -->
    <button data-psignal="${c.id}" class="ghost">Signal ▸</button>
    <div class="log-panel" data-signal-out="contact:${c.id}" hidden></div>`;
  if (!d.open) d.showModal();
  await Promise.all([
    drawPoints(c.id, body.querySelector('[data-points]')),
    drawTimeline(body.querySelector('[data-log-out]'), 'contact', c.id),
  ]);
}

export function closeRecord() {
  const d = el('#c-record');
  if (d.open) d.close();
}

click.recordclose = closeRecord;

// The same four the server allows (constants.CONTACT_KINDS).
const KINDS = [['recruiter', 'Recruiter'], ['hiring_manager', 'Hiring manager'],
  ['referral', 'Can refer me'], ['peer', 'Peer in my field']];

change.contactkind = async (sel) => {
  const r = await api(`/api/contacts/${sel.dataset.contactkind}/kind`, {
    method: 'POST', body: JSON.stringify({ kind: sel.value }),
  });
  sel.classList.toggle('on', r.kind !== 'recruiter');
  toast(`Saved: ${r.label}.`);
  await state.redraw();
};

click.keepwarm = async (id, b) => {
  const on = b.dataset.on === '1';
  await api(`/api/contacts/${id}/keep-warm`, { method: 'POST', body: JSON.stringify({ on }) });
  toast(on ? 'Keep-in-touch tasks are on again for this recruiter.'
    : 'No keep-in-touch task will be added for this recruiter.');
  b.dataset.on = on ? '0' : '1';
  b.textContent = on ? 'Stop keep-in-touch tasks' : 'Keep-in-touch tasks are off. Turn on';
  await state.redraw();
};

/* The recruiter's firm is not in Companies, so nothing could be queued for
   them. This adds the firm by the name on their record and puts them at it.
   Two requests, in this order: the firm must exist before a person can be at it. */
click.addfirm = async (contactId, b) => {
  const firm = await api('/api/companies', {
    method: 'POST', body: JSON.stringify({ name: b.dataset.firmname }),
  });
  await api(`/api/contacts/${contactId}`, {
    method: 'PATCH', body: JSON.stringify({ company_id: firm.id }),
  });
  toast(firm.result === 'added'
    ? `${firm.name} added to Companies, not started. This recruiter is now at it.`
    : `${firm.name} was already in Companies. This recruiter is now at it.`);
  closeRecord();
  await state.redraw();
};

// Emptied on close: a closed record must not keep a second, hidden copy of
// somebody's panels in the section.
el('#c-record').addEventListener('close', () => {
  current = null;
  el('#c-record-body').innerHTML = '';
  document.body.append(el('#toast'));
});
// A click on the backdrop lands on the dialog element itself.
el('#c-record').addEventListener('click', (e) => {
  if (e.target === e.currentTarget) closeRecord();
});
