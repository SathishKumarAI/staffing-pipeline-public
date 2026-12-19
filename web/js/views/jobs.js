/* Applications: the jobs you are going for, one record each.

   Owns: the add form, the list grouped by stage, a job's stage, resume and
   notes, and its interview rounds.
   Does not own: the open roles read from job boards (roles.js), the resume
   check (materials.js: this only hands the description across), or a firm's
   record (firm.js lists a firm's jobs and links here).

   A job comes in four ways: typed here, Track this job on a role, Track this
   job on a pasted job post, or the Save this job bookmark button, which
   arrives through `prefill` with nothing saved. */

import { ago, api, el, esc, goTo, state, toast } from '../core.js';
import { change, click, clickById } from '../actions.js';
import { checkAgainst } from './materials.js';

// Shown in this order: what has a date first, what is finished last.
const ORDER = ['interviewing', 'offer', 'applied', 'saved', 'closed'];

let opened = new Set();      // jobs unfolded, kept through a redraw
let kinds = {};

function remember() {
  opened = new Set([...document.querySelectorAll('#jobs-out details.job[open]')]
    .map((d) => +d.dataset.jobkey));
}

/* The next round that has not happened, or the last one that has. */
function roundLine(j, today) {
  const next = j.rounds.find((r) => r.day >= today);
  const last = [...j.rounds].reverse().find((r) => r.day < today);
  if (next) return `${kinds[next.kind].toLowerCase()} ${ago(next.day)}`;
  return last ? `last round ${ago(last.day)}` : '';
}

/* Redesign 12 (2026-12-19): each job is one row of a table-like list (role,
   firm, applied, stage, next round); pressing it opens everything below it,
   as before: stage, resume, note, rounds, the description. */
function job(j, r) {
  return `<details class="job" data-jobkey="${j.id}"${opened.has(j.id) ? ' open' : ''}>
    <summary class="job-row"><b>${esc(j.title)}</b><span>${esc(j.company)}</span>
      <span class="num">${j.applied_at ? esc(j.applied_at) : '<span class="meta">not yet</span>'}</span>
      <span><span class="badge stage-badge s-${esc(j.stage)}">${esc(j.stage)}</span></span>
      <span class="meta">${esc(roundLine(j, r.today)) || ''}</span></summary>
    <div class="job-body">
      <div class="log-form">
        <select data-jobstage="${j.id}" aria-label="Stage">${r.stages.map((s) =>
    `<option value="${s}"${s === j.stage ? ' selected' : ''}>${s}</option>`).join('')}</select>
        <input data-jobfield="resume" data-job="${j.id}" size="20" value="${esc(j.resume)}"
          placeholder="Resume file sent" aria-label="Resume file sent">
        <input data-jobfield="notes" data-job="${j.id}" size="44" value="${esc(j.notes)}"
          placeholder="Your note: saved when you leave the box" aria-label="Your note">
      </div>
      <div class="role-actions">
        ${j.description ? `<button data-jobcheck="${j.id}">Check my resume against this</button>` : ''}
        <button class="ghost" data-firm="${j.company_id}"
          title="The firm's record: its people, its tasks, its history">Open ${esc(j.company)}</button>
        ${/^https:\/\//.test(j.url) ? `<a class="ghost-link" href="${esc(j.url)}" target="_blank"
          rel="noopener noreferrer">Open the post</a>` : ''}
      </div>
      <p class="job-sub">Interview rounds</p>
      ${j.rounds.map((x) => `<div class="round">
        <span><b>${esc(kinds[x.kind])}</b> <span class="meta">${esc(x.day)}${
    x.who ? `, with ${esc(x.who)}` : ''}</span></span>
        <textarea data-roundnotes="${x.id}" rows="2" aria-label="Notes on this round"
          placeholder="After it: what they asked, what you would answer better">${esc(x.notes)}</textarea>
      </div>`).join('')}
      <div class="log-form">
        <input type="date" data-roundday aria-label="The day of the round">
        <select data-roundkind aria-label="What kind of round">${Object.entries(kinds).map(([k, v]) =>
    `<option value="${k}">${esc(v)}</option>`).join('')}</select>
        <input data-roundwho size="22" placeholder="Who you meet" aria-label="Who you meet">
        <button data-addround="${j.id}">Add round</button>
      </div>
      ${j.description ? `<details class="job-text"><summary>The job description</summary>
        <pre class="role-text">${esc(j.description)}</pre></details>` : ''}
    </div>
  </details>`;
}

export async function drawJobs() {
  const [r, firms] = await Promise.all([api('/api/jobs'), api('/api/companies?limit=500')]);
  kinds = r.round_kinds;
  if (document.querySelector('#jobs-out details.job')) remember();
  el('#job-firms').innerHTML = firms.map((c) => `<option value="${esc(c.name)}">`).join('');
  // One list, in ORDER: what has a date first, what is finished last.
  const sorted = ORDER.flatMap((s) => r.jobs.filter((j) => j.stage === s));
  el('#jobs-out').innerHTML = r.jobs.length
    ? `<div class="job-list"><div class="job-row job-head" aria-hidden="true"><span>Role</span><span>Firm</span>
        <span>Applied</span><span>Stage</span><span>Next round</span></div>
        ${sorted.map((j) => job(j, r)).join('')}</div>`
    : `<div class="me-card net-empty"><h3>No job is tracked yet.</h3>
        <p class="meta">Track one here, press Track on a role, or use the Save this job bookmark.</p>
        <p><button class="btn-primary" data-jobopen="1">Track a job</button>
          <button class="btn-secondary" data-goview="roles">Browse roles</button></p></div>`;
}

/* The Save this job bookmark button lands here with what it read from the
   page. It fills the form and saves nothing: you check it, then press. */
export function prefill(got) {
  el('#job-firm').value = got.get('firm') || '';
  el('#job-title').value = got.get('title') || '';
  el('#job-url').value = /^https:\/\//.test(got.get('url') || '') ? got.get('url') : '';
  el('#job-text').value = got.get('text') || '';
  el('#job-said').textContent = 'Read from the page you were on. Check the firm and the title, '
    + 'then press Track this job. Nothing is saved yet.';
  el('#job-dialog').showModal();
  el(got.get('firm') ? '#job-title' : '#job-firm').focus();
}

click.jobopen = () => el('#job-dialog').showModal();
click.jobclose = () => el('#job-dialog').close();

clickById['job-add'] = async (b) => {
  const firm = el('#job-firm').value.trim();
  const title = el('#job-title').value.trim();
  if (!firm) return toast('Which firm is the job at? Type its name.', true);
  if (!title) return toast('Type the job title.', true);
  b.disabled = true;
  try {
    // A firm you already have is returned untouched; a new name is added.
    const c = await api('/api/companies', { method: 'POST', body: JSON.stringify({ name: firm }) });
    const made = await api('/api/jobs', { method: 'POST', body: JSON.stringify({
      company_id: c.id, title, url: el('#job-url').value.trim(),
      description: el('#job-text').value,
    }) });
    opened.add(made.id);
    toast(`Tracking ${made.title}.` + (c.result === 'added' ? ` ${c.name} was added to Companies.` : ''));
    ['#job-firm', '#job-title', '#job-url', '#job-text'].forEach((s) => { el(s).value = ''; });
    el('#job-said').textContent = '';
    el('#job-dialog').close();
    await state.redraw();
  } finally { b.disabled = false; }
};

const patch = (id, body) => api(`/api/jobs/${id}`, { method: 'PATCH', body: JSON.stringify(body) });

change.jobstage = async (sel) => {
  remember();
  await patch(sel.dataset.jobstage, { stage: sel.value });
  toast(`Moved to ${sel.value}.`);
  await state.redraw();
};

// No redraw: the box you are in keeps its place and the next one its focus.
change.jobfield = async (input) => {
  await patch(input.dataset.job, { [input.dataset.jobfield]: input.value });
  toast('Saved.');
};

change.roundnotes = async (box) => {
  await api(`/api/rounds/${box.dataset.roundnotes}`, {
    method: 'PATCH', body: JSON.stringify({ notes: box.value }),
  });
  toast('Saved.');
};

click.addround = async (id, b) => {
  const f = b.closest('.log-form');
  const day = f.querySelector('[data-roundday]').value;
  remember();
  await api(`/api/jobs/${id}/rounds`, { method: 'POST', body: JSON.stringify({
    kind: f.querySelector('[data-roundkind]').value,
    who: f.querySelector('[data-roundwho]').value, ...(day ? { day } : {}),
  }) });
  toast('Round added.');
  await state.redraw();
};

/* Hands the description to the check on My materials, kept under the firm. */
click.jobcheck = async (id) => {
  const j = (await api('/api/jobs')).jobs.find((x) => x.id === +id);
  await goTo('me');
  await checkAgainst([j.title, j.company, '', j.description].join('\n'),
    { id: j.company_id, name: j.company });
  el('#ats-job').scrollIntoView({ block: 'start' });
};
