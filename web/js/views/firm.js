/* One firm, in one place: what it is, where it stands, who you know there,
   what is open on it, and everything that has passed between you.

   Before this a firm was spread over four screens. Its stage was on Companies
   and the Board, its tasks on Today, its people on Recruiters, and nothing
   joined them: "who do I know at Vaco, and what do I owe them" took three
   screens and a search. Greenhouse and Attio both answer that with one record.

   Opened from the firm's name wherever a firm is named: Companies, the Board,
   Today. So the dialog is NOT inside a view's <section>, unlike the recruiter
   record: a dialog inside a hidden section does not show, and this one must
   open from any screen. The panels in it are found by their closest dialog.

   It draws almost nothing of its own. The three chips are companies.js's, the
   task cards are taskcard.js's, History is timeline.js, Signal is research.js.
   Its one route, GET /api/companies/{id}, returns the firm with its active
   recruiters and its open tasks. */

import { api, avatar, el, esc, goTo, state, toast } from '../core.js';
import { change, click } from '../actions.js';
import { checkAgainst, setFirm } from './materials.js';
import { showSection } from './playbook.js';
import { replyBox } from './reply.js';
import { prioritySelect, stageSelect, tierSelect } from './companies.js';
import { taskCard } from './taskcard.js';
import { drawTimeline } from './timeline.js';
import './research.js';        // registers the Signal panel's actions
import './drafts.js';          // registers Draft on a task card
import { noteRecent } from '../recents.js';

let current = null;      // the firm on show, or null

/* What the outside lists say about this firm (`staffing lists`): the day you
   followed it on LinkedIn, the majors it employed on OPT, and how many majors
   it hires from. One line, and nothing when no list names the firm. */
function marks(l) {
  if (!l) return '';
  const said = [
    l.follows ? `You follow them on LinkedIn, since ${esc(l.follows)}` : '',
    l.opt.length ? `Employed graduates on OPT in ${esc(l.opt.join(', '))}` : '',
    l.majors ? `Hires from ${l.majors} major${l.majors === 1 ? '' : 's'}` : '',
  ].filter(Boolean);
  return said.length ? `<p class="meta record-marks">${said.join('. ')}.</p>` : '';
}

export const openFirmId = () => current;

export async function showFirm(id) {
  const c = await api(`/api/companies/${id}`);
  const d = el('#firm-record');
  // Noted on the first show only, not on every redraw of an open record.
  if (current !== c.id) noteRecent(c, 'firm');
  current = c.id;
  const started = c.started_at || c.status !== state.statuses[0];
  // Into the body, never the dialog: the toast lives in an open dialog.
  const body = el('#firm-record-body');
  body.innerHTML = `
    <header class="record-head">
      <span class="avatar sq" aria-hidden="true">${esc((c.name || '?')[0].toUpperCase())}</span>
      <div class="grow">
        <h3>${esc(c.name)}</h3>
        <p>${[c.category, c.hq].filter(Boolean).map(esc).join(', ')}</p>
        <p>${c.website ? `<a href="${esc(c.website)}" target="_blank" rel="noreferrer">site</a> ` : ''}
          ${c.linkedin ? `<a href="${esc(c.linkedin)}" target="_blank" rel="noreferrer">LinkedIn</a>` : ''}
          ${c.verified ? '' : '<span class="unverified">not verified yet</span>'}</p>
      </div>
      <button class="icon-btn" data-firmclose title="Close" aria-label="Close">×</button>
    </header>
    <div class="record-set">${tierSelect(c)} ${prioritySelect(c)} ${stageSelect(c)}
      ${PREP[c.status] ? `<button class="ghost" data-playbooksection="${PREP[c.status][0]}"
        title="Opens the Playbook at the part for this stage">${PREP[c.status][1]}</button>` : ''}</div>
    ${marks(c.lists)}
    <label class="record-notes">Your note on this firm
      <input data-notes="${c.id}" value="${esc(c.notes)}" placeholder="Saved when you leave the box"></label>

    <h3>People here <span class="n">${c.contacts.length}</span></h3>
    ${c.contacts.length ? `<div class="record-list">${c.contacts.map((p) => `
      <button data-recent="${p.id}" data-name="${esc(p.name)}" title="Open ${esc(p.name)}'s record">
        ${avatar(p.name)}<span>${esc(p.name)}</span>
        <span class="meta">${esc(p.title || p.email || p.phone || '')}</span></button>`).join('')}</div>`
    : `<p class="empty">Nobody named here yet. A recruiter filed under this
        firm's name shows up in this list.</p>`}
    ${c.import.n ? `<button class="ghost" data-crmsearch="${esc(c.import.q)}"
      title="A search of the import for this firm's name. It can also match a longer name that holds it.">Up to ${c.import.n} in the CRM import</button>` : ''}

    <h3>Open work <span class="n">${c.tasks.length}</span></h3>
    ${c.tasks.length ? c.tasks.map((t) => taskCard(t, c.kinds, { firm: false })).join('')
    : started ? '<p class="empty">Nothing open on this firm.</p>'
      : `<p class="empty">Not started. Starting queues research, apply and outreach.</p>
         <button class="primary" data-firmstart="${c.id}">Start this firm</button>`}
    <!-- What comes after a reply: a call, an interview, a thank-you. The app
         cannot know the day, so you give it. -->
    <div class="log-form">
      <select data-taskkind aria-label="What kind of task">${NEXT_KINDS.map((k) =>
        `<option value="${k}">${esc(c.kinds[k] || k)}</option>`).join('')}</select>
      <input type="date" data-taskdue aria-label="The day it is due">
      <input data-tasknote size="22" placeholder="A note: who, where" aria-label="A note">
      <button data-addtask="${c.id}">Add task</button>
    </div>

    <h3>Sent to a client <span class="n">${c.submissions.length}</span></h3>
    ${c.submissions.map((s) => `<div class="sub-row">
      <b>${esc(s.client)}</b>
      <span class="meta">${[s.role, s.rate, s.day, s.resume ? `sent ${s.resume}` : '']
        .filter(Boolean).map(esc).join(', ')}</span>
      <select class="chip ${s.outcome ? 'on' : ''}" data-suboutcome="${s.id}" aria-label="What came of it">
        ${['', 'interview', 'rejected', 'offer', 'withdrawn'].map((o) =>
          `<option value="${o}"${o === s.outcome ? ' selected' : ''}>${o || 'no word yet'}</option>`).join('')}
      </select>
      ${s.also_at.length ? `<span class="meta warn">also sent there by ${s.also_at.map(esc).join(', ')}</span>` : ''}
      ${s.outcome === 'offer' ? `<div class="log-form offer-form">
        <input data-offerpay size="9" placeholder="80 or 165000" aria-label="Pay in dollars"
          value="${s.offer ? esc(s.offer.pay) : ''}">
        <select data-offerbasis aria-label="Per hour or per year">
          <option value="hourly"${s.offer?.basis === 'salary' ? '' : ' selected'}>per hour</option>
          <option value="salary"${s.offer?.basis === 'salary' ? ' selected' : ''}>per year</option>
        </select>
        <input data-offerterms size="9" placeholder="W2, C2C" aria-label="Terms"
          value="${s.offer ? esc(s.offer.terms) : ''}">
        <input data-offerbenefits size="18" placeholder="Benefits" aria-label="Benefits"
          value="${s.offer ? esc(s.offer.benefits) : ''}">
        <button data-saveoffer="${s.id}">Save offer</button></div>` : ''}
    </div>`).join('')}
    <div data-offers></div>
    <div class="log-form">
      <input data-subclient size="18" placeholder="Client's name" aria-label="Client's name">
      <input data-subrole size="18" placeholder="Role" aria-label="Role">
      <input data-subrate size="10" placeholder="Rate" aria-label="Rate">
      <input data-subresume size="18" placeholder="Resume file sent" aria-label="Resume file sent"
        value="${esc(c.resume_name)}">
      <label class="check"><input type="checkbox" data-subconfirm> record it even if another firm sent me there</label>
      <button data-addsub="${c.id}">Record it</button>
    </div>

    ${c.jobs.length ? `<h3>Applications <span class="n">${c.jobs.length}</span></h3>
      ${c.jobs.map((j) => `<div class="sub-row"><span>${esc(j.title)}</span>
        <span class="meta">${esc(j.stage)}, saved ${esc(j.saved_at)}</span></div>`).join('')}
      <button class="ghost" data-firmjobs title="Stages, notes and interview rounds are there">Open Applications</button>` : ''}

    <h3>Job posts <span class="n">${c.posts.length}</span></h3>
    ${c.posts.map((p) => `<div class="sub-row"><span>${esc(p.title)}</span>
      <span class="meta">${esc(p.saved_at)}</span>
      <button class="ghost" data-postcheck="${p.id}" data-firm="${c.id}">Check again</button></div>`).join('')}
    <button class="ghost" data-firmcheck="${c.id}" data-name="${esc(c.name)}"
      title="Goes to My materials. The check you run there is kept under this firm.">Check a job post for this firm</button>

    <h3>Job board</h3>
    <!-- Three states, as on the Companies row: found, looked and none named,
         nobody looked. The address is one you paste from the firm's own
         careers page. It is never worked out from the firm's name or domain. -->
    <p class="meta">${c.board_type
      ? `Set: ${esc(c.board_type)}, ${esc(c.board_slug)}.`
      : c.board_checked ? `Their careers page names none, checked ${esc(c.board_checked)}.`
        : 'Not set, and their careers page has not been read.'}</p>
    ${c.board_type ? `<p><button data-jobs="${c.id}" class="ghost">Open roles ▸</button></p>
      <div data-jobs-out="${c.id}"></div>` : ''}
    <div class="log-form">
      <input data-boardurl size="38" aria-label="Job board address"
        placeholder="Paste a Greenhouse, Lever, Ashby or SmartRecruiters address">
      <button data-setboard="${c.id}">Set board</button>
    </div>

    ${replyBox('company', c.id)}
    <h3>History</h3>
    <div data-log-out="company:${c.id}"></div>
    <h3>Signal</h3>
    <!-- Behind a button: it is the part that reaches the open web. -->
    <button data-signal="${c.id}" class="ghost">Signal ▸</button>
    <div class="log-panel" data-signal-out="company:${c.id}" hidden></div>`;
  if (!d.open) d.showModal();
  await drawTimeline(body.querySelector('[data-log-out]'), 'company', c.id);
  if (c.submissions.some((s) => s.outcome === 'offer')) await drawOffers(body);
}

/** Redraw the record if one is open. main.js calls this from state.redraw, so
 *  ticking a task Done inside the record removes it from the record too. */
export async function refreshFirm() {
  if (current !== null) await showFirm(current);
}

/* The Playbook section worth reading at each stage, and what the link says. */
const PREP = {
  'Not Started': ['reach', 'Find a recruiter and write to them'],
  'Applied': ['your-guide', 'What to do next'],
  'Recruiter Contacted': ['how-to-talk', 'How to talk to them'],
  'Call Scheduled': ['first-call', 'Prepare for the call'],
  'Submitted to Client': ['ask-recruiter', 'What to ask the recruiter'],
  'Interview': ['hiring-manager', 'Prepare for the interview'],
  'Offer': ['negotiation', 'Before you answer the offer'],
};
// The kinds you add by hand. The first four tasks are queued by Start.
const NEXT_KINDS = ['call', 'check_in', 'interview', 'thank_you', 'follow_up'];

const leave = () => el('#firm-record').close();
const PAY_NOTE = `An hourly rate is counted as 40 hours for 48 weeks, because an hourly contract
  does not pay for time off. On C2C or 1099, 7.65% comes off for the Social Security and
  Medicare an employer pays on W2. Health insurance, a retirement match and income tax are
  not counted. Rough, and general information, not tax advice.`;

click.playbooksection = async (id) => { leave(); await goTo('playbook'); showSection(id); };

click.firmjobs = async () => { leave(); await goTo('jobs'); };

click.crmsearch = async (q) => {
  leave();
  el('#crm-q').value = q;
  await goTo('crm');
};

click.addtask = async (id, b) => {
  const f = b.closest('.log-form');
  const due = f.querySelector('[data-taskdue]').value;
  await api('/api/tasks', { method: 'POST', body: JSON.stringify({
    company_id: +id, kind: f.querySelector('[data-taskkind]').value,
    notes: f.querySelector('[data-tasknote]').value, ...(due ? { due } : {}),
  }) });
  toast('Task added.');
  await state.redraw();
};

click.addsub = async (id, b) => {
  const f = b.closest('.log-form');
  const client = f.querySelector('[data-subclient]').value.trim();
  if (!client) return toast("Type the client's name first.", true);
  // A clash with another firm is the server's 409, shown as its own sentence.
  await api(`/api/companies/${id}/submissions`, { method: 'POST', body: JSON.stringify({
    client, role: f.querySelector('[data-subrole]').value,
    rate: f.querySelector('[data-subrate]').value,
    resume: f.querySelector('[data-subresume]').value,
    confirm: f.querySelector('[data-subconfirm]').checked,
  }) });
  toast(`Recorded: sent to ${client}.`);
  await state.redraw();
};

change.suboutcome = async (sel) => {
  await api(`/api/submissions/${sel.dataset.suboutcome}`, {
    method: 'PATCH', body: JSON.stringify({ outcome: sel.value }),
  });
  toast('Saved.');
  await state.redraw();
};

/* Every offer you hold, at any firm, as the W2 salary it is roughly worth,
   best first. Drawn in a firm's record only when that firm has made one. The
   arithmetic is the server's (payterms.py); each row's tooltip says how its
   figure was made and the line under the list says what is left out. */
async function drawOffers(body) {
  const r = await api('/api/offers');
  if (!r.offers.length) return;
  const usd = (n) => `$${Math.round(n).toLocaleString()}`;
  body.querySelector('[data-offers]').innerHTML = `
    <table class="facts"><thead><tr><th>Offer</th><th>As stated</th><th>Like a W2 salary of</th>
      <th>Below the best</th></tr></thead><tbody>${r.offers.map((o) => `<tr title="${esc(o.how)}">
        <td>${esc(o.company)}<span class="meta"> for ${esc(o.client)}</span></td>
        <td>${usd(o.pay)} ${o.basis === 'hourly' ? 'an hour' : 'a year'}${o.terms ? `, ${esc(o.terms)}` : ''}</td>
        <td>${usd(o.comparable)}</td>
        <td>${o.below_top ? usd(o.below_top) : 'the best'}</td></tr>`).join('')}</tbody></table>
    <p class="meta">${PAY_NOTE}</p>`;
}

click.saveoffer = async (sid, b) => {
  const f = b.closest('.offer-form');
  await api(`/api/submissions/${sid}/offer`, { method: 'PUT', body: JSON.stringify({
    pay: f.querySelector('[data-offerpay]').value, basis: f.querySelector('[data-offerbasis]').value,
    terms: f.querySelector('[data-offerterms]').value,
    benefits: f.querySelector('[data-offerbenefits]').value,
  }) });
  toast('Offer saved.');
  await state.redraw();
};

const firmOf = async (id) => {
  const c = await api(`/api/companies/${id}`);
  return { id: c.id, name: c.name };
};

click.postcheck = async (postId, b) => {
  const firm = await firmOf(b.dataset.firm);
  const post = await api(`/api/resume/posts/${postId}`);
  leave(); await goTo('me');
  await checkAgainst(post.text, firm);
};

click.firmcheck = async (id, b) => {
  leave(); await goTo('me');
  setFirm({ id: +id, name: b.dataset.name });
  el('#ats-job').focus();
};

click.firm = (id) => showFirm(+id);
click.firmclose = () => el('#firm-record').close();

click.setboard = async (id, b) => {
  const url = b.closest('.log-form').querySelector('[data-boardurl]').value.trim();
  if (!url) return toast('Paste the board address first.', true);
  // A bad address is the server's 400, shown as its own sentence, and the box
  // keeps what you typed so you can fix it.
  const r = await api(`/api/companies/${id}/board`, {
    method: 'POST', body: JSON.stringify({ url }),
  });
  toast(`Board set: ${r.board_type}, ${r.board_slug}. Open roles will work now.`);
  await state.redraw();
};

click.firmstart = async (id) => {
  const r = await api('/api/queue/start', {
    method: 'POST', body: JSON.stringify({ company_ids: [+id] }),
  });
  toast(`Started. ${r.tasks_created} tasks queued.`);
  await state.redraw();
};

/* What was changed in here shows on the screen behind: a stage set in the
   record is the stage in the Companies row and the column on the Board. */
el('#firm-record').addEventListener('close', async () => {
  current = null;
  el('#firm-record-body').innerHTML = '';
  document.body.append(el('#toast'));
  await state.redraw();
});
// A click on the backdrop lands on the dialog element itself.
el('#firm-record').addEventListener('click', (e) => {
  if (e.target === e.currentTarget) e.currentTarget.close();
});
