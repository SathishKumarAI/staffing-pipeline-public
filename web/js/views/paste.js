/* Paste: one box. Whatever you paste, it says what it is and what it found,
   and you file it.

   Six things it reads, and the server says which (src/staffing/pastekinds.py
   and routes/paste.py):
     person    one profile or signature        -> a recruiter
     people    several addresses               -> several recruiters
     firms     a name on each line             -> several firms, with a board if a link is there
     job_post  a job description               -> the resume check, or an Apply task
     reply     text with a known recruiter's address -> their reply, logged, and the next step
     invite    a firm, a step and a day        -> a task on that day

   The middle step is the point in every one: it shows what it read before
   anything is saved, and "Read it as one person" is there for the day it reads
   the kind wrong.

   It reads text you already had on screen. Nothing here fetches anything:
   src/staffing/paste.py has no network import at all, which is the guarantee
   and not a promise. */

import { api, el, esc, goTo, state, toast } from '../core.js';
import { click, clickById } from '../actions.js';
import { checkAgainst } from './materials.js';
import { replyBox } from './reply.js';

const LABEL = {
  name: 'Name', title: 'Title', company: 'Company', email: 'Email',
  phone: 'Phone', profile_url: 'LinkedIn', scheduling_link: 'Booking link',
  location: 'Where',
};
const KIND = { person: 'one person', people: 'several people', firms: 'a list of firms',
  job_post: 'a job post', reply: 'a reply', invite: 'an invitation' };
const STEPS = [['call', 'Call with the recruiter'], ['check_in', 'Ask about your submission'],
  ['interview', 'Interview'], ['thank_you', 'Send a thank-you note']];

let got = null;        // what the server read, or null
let source = '';       // the text it was read from

/* Redesign 09 (2026-12-19): the six kinds are chips above the box. The one
   read lights up; pressing one reads the text as that kind. A reply and an
   invitation need someone on file, so they light up but cannot be forced. */
function lightKind() {
  document.querySelectorAll('#paste-kinds [data-pasteas]').forEach((b) =>
    b.setAttribute('aria-pressed', String(!!got && b.dataset.pasteas === got.kind)));
}

export async function drawPaste() {
  const out = el('#paste-out');
  lightKind();
  if (!got) {
    out.innerHTML = `<h2>What I found</h2>
      <p class="empty">Paste on the left and press Read it (Ctrl+Enter). What it reads shows here.</p>`;
    return;
  }
  out.innerHTML = `
    <h2>What I found</h2>
    <p class="meta paste-kind">Read as <b>${esc(KIND[got.kind] || got.kind)}</b>: ${esc(got.why)}.
      ${got.kind === 'person' ? ''
      : '<button class="ghost" id="paste-as-person">Read it as one person</button>'}</p>
    ${DRAW[got.kind](got)}`;
  // A reply is read by the same box a record uses; hand it the text and press Read.
  if (got.kind === 'reply') {
    const box = out.querySelector('[data-replybox]');
    box.querySelector('[data-replytext]').value = source;
    box.querySelector('[data-replyread]').click();
  }
}

/* ---------------------------------------------------------------- one person */
function person(p) {
  const rows = Object.keys(LABEL).map((k) => {
    const value = p.fields[k] || '';
    const from = p.evidence[k] || '';
    return `
      <label class="paste-field">
        <span>${esc(LABEL[k])}</span>
        <input data-p="${k}" value="${esc(value)}"
          placeholder="${value ? '' : 'not found: type it if you have it'}">
        ${from && value ? `<small class="meta">read from: ${esc(from.slice(0, 90))}</small>`
          : '<small class="meta">&nbsp;</small>'}
      </label>`;
  }).join('');
  return `
    ${p.notes.length ? `<div class="gap-list">${p.notes.map((n) =>
      `<p>${esc(n)}</p>`).join('')}</div>` : ''}
    <div class="form paste-form">${rows}</div>
    <div class="paste-actions">
      <button class="primary" id="paste-file">File this recruiter</button>
      <button class="ghost" id="paste-clear">Discard</button>
    </div>`;
}

/* ------------------------------------------------------- several at one time */
const tick = (i, on) => `<input type="checkbox" data-pick="${i}"${on ? ' checked' : ''}>`;

const DRAW = {
  person: (g) => person(g.person),

  people: (g) => `
    <table class="paste-list"><thead><tr><th></th><th>Name</th><th>Email</th><th></th></tr></thead>
    <tbody>${g.people.map((p, i) => `<tr>
      <td>${tick(i, !p.known && !!p.name)}</td>
      <td><input data-pname="${i}" value="${esc(p.name)}" aria-label="Name"
        placeholder="no name beside this address: type it"></td>
      <td>${esc(p.email)}</td>
      <td class="meta">${p.known ? 'already on file' : ''}</td></tr>`).join('')}</tbody></table>
    <div class="paste-actions">
      <button class="primary" id="paste-add-people">Add the ticked recruiters</button>
      <button class="ghost" id="paste-clear">Discard</button>
    </div>`,

  firms: (g) => `
    <table class="paste-list"><thead><tr><th></th><th>Firm</th><th>Job board</th><th></th></tr></thead>
    <tbody>${g.firms.map((f, i) => `<tr>
      <td>${tick(i, !f.known && !!f.name)}</td>
      <td><input data-fname="${i}" value="${esc(f.name)}" aria-label="Firm's name"
        placeholder="this line is only a link: type the firm's name"></td>
      <td class="meta">${f.board_type ? `${esc(f.board_type)}, ${esc(f.board_slug)}`
        : f.url ? 'a link, but not to a job board' : ''}</td>
      <td class="meta">${f.known ? 'already in Companies' : ''}</td></tr>`).join('')}</tbody></table>
    <div class="paste-actions">
      <button class="primary" id="paste-add-firms">Add the ticked firms</button>
      <button class="ghost" id="paste-clear">Discard</button>
    </div>`,

  job_post: (g) => `
    <p><b>${esc(g.post.title)}</b>${g.firm ? ` <span class="meta">for ${esc(g.firm.name)}</span>`
      : ' <span class="meta">no firm on your list is named in it</span>'}</p>
    ${g.post.facts.length ? `<p class="meta">It says: ${g.post.facts.map((f) =>
      `${esc(f.label.toLowerCase())} ${esc(f.value)}`).join(', ')}.</p>` : ''}
    <ul class="kw">${g.post.skills.map((s) => `<li class="found">${esc(s)}</li>`).join('')}</ul>
    <p class="meta">${g.post.skills_n} skills and tools named.</p>
    <div class="paste-actions">
      <button class="primary" id="paste-check">Check my resume against this</button>
      ${g.firm ? `<button id="paste-apply">Add an Apply task for ${esc(g.firm.name)}</button>
        <button id="paste-track">Track this job</button>` : ''}
      <button class="ghost" id="paste-clear">Discard</button>
    </div>`,

  reply: (g) => `
    <p>From <b>${esc(g.contact.name)}</b>${g.contact.company
      ? ` <span class="meta">at ${esc(g.contact.company)}</span>` : ''}.</p>
    ${replyBox('contact', g.contact.id)}
    <div class="paste-actions"><button class="ghost" id="paste-clear">Discard</button></div>`,

  invite: (g) => `
    <p><b>${esc(g.firm.name)}</b> <span class="meta">read from "${esc(g.task.day_from)}"</span></p>
    ${g.facts.length ? `<p class="meta">It says: ${g.facts.map((f) =>
      `${esc(f.label.toLowerCase())} ${esc(f.value)}`).join(', ')}.</p>` : ''}
    <div class="log-form">
      <select id="paste-step" aria-label="What it is">${STEPS.map(([k, label]) =>
        `<option value="${k}"${g.task.kind === k ? ' selected' : ''}>${label}</option>`).join('')}</select>
      <input type="date" id="paste-day" value="${esc(g.task.due)}" aria-label="The day">
      <button class="primary" id="paste-add-task">Add this task</button>
      <button class="ghost" id="paste-clear">Discard</button>
    </div>`,
};

/* ------------------------------------------------------------------ actions */
const clear = async () => { got = null; source = ''; el('#paste-in').value = ''; await drawPaste(); };

clickById['paste-read'] = async () => {
  const text = el('#paste-in').value;
  if (!text.trim()) return toast('Paste something first.', true);
  source = text;
  got = await api('/api/paste/smart', { method: 'POST', body: JSON.stringify({ text }) });
  await drawPaste();
  el('#paste-out').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
};

// The way out when the kind was read wrong: the old single reader.
clickById['paste-as-person'] = async () => {
  const p = await api('/api/paste', { method: 'POST', body: JSON.stringify({ text: source }) });
  got = { kind: 'person', why: 'you asked for it', person: p };
  await drawPaste();
};

clickById['paste-clear'] = clear;

click.pasteas = async (kind) => {
  const text = el('#paste-in').value;
  if (!text.trim()) return toast('Paste something first.', true);
  source = text;
  if (kind === 'person') return clickById['paste-as-person']();
  got = await api('/api/paste/smart', { method: 'POST', body: JSON.stringify({ text, as: kind }) });
  return drawPaste();
};

clickById['paste-file'] = async (b) => {
  const val = (k) => (el(`[data-p="${k}"]`) || {}).value?.trim() || '';
  if (!val('name')) return toast('A contact needs a name. Type one.', true);
  b.disabled = true;
  try {
    const made = await api('/api/contacts', {
      method: 'POST',
      body: JSON.stringify({
        name: val('name'), title: val('title'), company: val('company'),
        email: val('email'), phone: val('phone'), location: val('location'),
        profile_url: val('profile_url'), scheduling_link: val('scheduling_link'),
        source: 'paste',
        notes: 'Read from pasted text.',
      }),
    });
    toast(made.company_name
      ? `${made.name} filed under ${made.company_name}. No outreach task queued.`
      : `${made.name} filed. "${val('company')}" matched no company on your list.`);
    await clear();
  } finally { b.disabled = false; }
};

const ticked = () => [...el('#paste-out').querySelectorAll('[data-pick]:checked')].map((c) => +c.dataset.pick);

/* One request for each ticked row, in order. A row that is refused is named
   and the rest still go: twenty people must not be lost to one bad line. */
clickById['paste-add-people'] = async (b) => {
  const rows = ticked().map((i) => ({ email: got.people[i].email,
    name: el(`[data-pname="${i}"]`).value.trim() }));
  if (!rows.length) return toast('Tick at least one.', true);
  if (rows.some((r) => !r.name)) return toast('A ticked row has no name. Type it, or untick the row.', true);
  b.disabled = true;
  let added = 0; const failed = [];
  for (const r of rows) {
    try {
      await api('/api/contacts', { method: 'POST', body: JSON.stringify({
        ...r, source: 'paste', notes: 'Read from a pasted list.' }) });
      added += 1;
    } catch (e) { failed.push(r.email); }
  }
  b.disabled = false;
  toast(`${added} recruiter${added === 1 ? '' : 's'} added.`
    + (failed.length ? ` Not added: ${failed.join(', ')}.` : ''), failed.length > 0);
  await clear();
  await state.redraw();
};

clickById['paste-add-firms'] = async (b) => {
  const rows = ticked().map((i) => ({ ...got.firms[i], name: el(`[data-fname="${i}"]`).value.trim() }));
  if (!rows.length) return toast('Tick at least one.', true);
  if (rows.some((r) => !r.name)) return toast("A ticked row has no firm name. Type it, or untick the row.", true);
  b.disabled = true;
  let added = 0; let boards = 0; const failed = [];
  for (const r of rows) {
    try {
      const firm = await api('/api/companies', { method: 'POST', body: JSON.stringify({ name: r.name }) });
      if (firm.result === 'added') added += 1;
      // A board only from the link that was in the line, and only where the
      // firm has none: the server refuses to guess one, and so does this.
      if (r.board_type && !firm.board_type) {
        await api(`/api/companies/${firm.id}/board`, { method: 'POST', body: JSON.stringify({ url: r.url }) });
        boards += 1;
      }
    } catch (e) { failed.push(r.name); }
  }
  b.disabled = false;
  toast(`${added} firm${added === 1 ? '' : 's'} added${boards ? `, ${boards} with a job board` : ''}.`
    + (failed.length ? ` Not added: ${failed.join(', ')}.` : ''), failed.length > 0);
  await clear();
  await state.redraw();
};

clickById['paste-check'] = async () => {
  const text = source; const firm = got.firm;
  await goTo('me');
  await checkAgainst(text, firm);
};

clickById['paste-apply'] = async () => {
  await api('/api/tasks', { method: 'POST', body: JSON.stringify({
    company_id: got.firm.id, kind: 'apply', notes: got.post.title }) });
  toast(`Apply task added for ${got.firm.name}.`);
  await state.redraw();
};

clickById['paste-track'] = async () => {
  const j = await api('/api/jobs', { method: 'POST', body: JSON.stringify({
    company_id: got.firm.id, title: got.post.title, description: source }) });
  toast(`Tracking ${j.title}. It is in Applications.`);
  await state.redraw();
};

clickById['paste-add-task'] = async () => {
  await api('/api/tasks', { method: 'POST', body: JSON.stringify({
    company_id: got.firm.id, kind: el('#paste-step').value, due: el('#paste-day').value,
    notes: source.replace(/\s+/g, ' ').trim().slice(0, 160) }) });
  toast(`Added for ${got.firm.name} on ${el('#paste-day').value}.`);
  await clear();
  await state.redraw();
};

// Ctrl/Cmd+Enter reads, because the hands are already in the box.
el('#paste-in').addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') clickById['paste-read']();
});

click.pastedemo = async (_v, b) => {
  el('#paste-in').value = b.dataset.sample;
  return clickById['paste-read']();
};
