/* My materials: the eight answers, how far along they are, and the resume
   keyword check.

   Owns the only <form> in the app, so it owns the submit listener too.
   Does not own the matching: that is src/staffing/ats.py, word for word. */

import { api, copyable, el, esc, state, toast } from '../core.js';
import { changeById, click, clickById } from '../actions.js';

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

/* A number that counts up to its value once, when it is drawn. It answers the
   press that drew it; with reduced motion it is simply the number. */
function countUp(node) {
  const to = Number(node.dataset.count);
  if (!to || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const t0 = performance.now();
  const step = (t) => {
    const k = Math.min(1, (t - t0) / 420);
    node.textContent = Math.round(to * (1 - (1 - k) ** 3));
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
const meter = (pct) => `<span class="bar-track tall"><span class="bar-fill"
  style="width:${pct}%;background:var(--accent)"></span></span>`;

export async function drawProfile() {
  const profile = await api('/api/profile');
  const form = el('#profile-form');
  [...form.elements].forEach((f) => {
    if (!f.name) return;
    if (f.type === 'checkbox') f.checked = !!profile[f.name];
    else f.value = profile[f.name] || '';
  });
  /* Every material, done or not, so the list reads as progress and not only
     as a list of faults. A missing one is a button to its own field. */
  const steps = profile.checklist;
  const done = steps.filter((s) => s.done).length;
  el('#gaps').innerHTML = `
    <p class="score"><b data-count="${done}">${done}</b> of ${steps.length} ready</p>
    ${meter((done / steps.length) * 100)}
    <ol class="steps alist">${steps.map((s, i) => `
      <li class="${s.done ? 'done' : ''}" style="--i:${i}">${s.done
        ? `<span>${esc(cap(s.label))}</span><span class="meta">done</span>`
        : `<button class="ghost" data-focusfield="${esc(s.field)}">${esc(cap(s.label))}</button>
           <span class="meta">missing</span>`}</li>`).join('')}</ol>
    <p class="meta">${done === steps.length
      ? 'Nothing is blocking your first outreach.'
      : 'Recruiters ask for these in the first two minutes. Press one to go to its box.'}</p>`;
  countUp(el('#gaps [data-count]'));
  /* The file's name, not its path: the path is for the reader on this machine. */
  const path = profile.resume_path || '';
  el('#me-resume-name').textContent = path ? `File: ${path.split(/[\\/]/).pop()}` : '';
  await drawSaved();

  /* The one optional dependency the app has, stated on the setup screen rather
     than discovered as a 503 two clicks into a company. Absent is a normal
     state: every other route works without it and scoring is the only thing
     that does not. */
  el('#llm-status').innerHTML = state.llm.configured
    ? `Scoring is available — <b>${esc(state.llm.model)}</b> on
       ${esc(state.llm.url)}, on this machine. It reads the fields above and
       writes nothing.`
    : `<b>No local model.</b> Everything here works without one; only
       “Score these” on a firm's open roles needs it. Start an OpenAI-compatible
       server on loopback (<code>ollama serve</code>) and reload.
       ${state.llm.detail ? `<span class="meta">${esc(state.llm.detail)}</span>` : ''}`;
}

/* Posts you checked before, newest first. Hidden until there is one. */
async function drawSaved() {
  const posts = await api('/api/resume/posts');
  const sel = el('#ats-saved');
  sel.hidden = !posts.length;
  sel.innerHTML = `<option value="">A post you checked before\u2026</option>${posts.map((p) =>
    `<option value="${p.id}">${esc(p.saved_at)}  ${esc(p.title)}</option>`).join('')}`;
}

changeById['ats-saved'] = async (sel) => {
  if (!sel.value) return;
  el('#ats-job').value = (await api(`/api/resume/posts/${sel.value}`)).text;
  sel.value = '';
};

clickById['ats-readfile'] = async () => {
  const r = await api('/api/resume/read-file', { method: 'POST' });
  el('[name=resume_text]').value = r.text;
  toast(`Read ${r.text.length.toLocaleString()} characters. Check them, then press Check my resume.`);
};

click.focusfield = (name) => {
  const f = el(`#profile-form [name="${name}"]`);
  f.scrollIntoView({ block: 'center' });
  f.focus();
};

/* The check saves the resume text first: the server matches against what is
   stored, so what you see checked is what the next check will use too. */
clickById['ats-check'] = async () => {
  const resume = el('[name=resume_text]').value;
  const job = el('#ats-job').value;
  if (!resume.trim()) return toast('Paste your resume text first.', true);
  if (!job.trim()) return toast('Paste the job post or the message from the recruiter first.', true);
  const profile = await api('/api/profile', {
    method: 'PUT', body: JSON.stringify({ resume_text: resume }),
  });
  const r = await api('/api/resume/match', {
    method: 'POST',
    body: JSON.stringify({ job_text: job, ...(forFirm ? { company_id: forFirm.id } : {}) }),
  });
  const out = el('#ats-out');
  await drawSaved();
  const skills = r.keywords.filter((k) => k.kind === 'skill');
  const repeated = r.keywords.filter((k) => k.kind !== 'skill');
  const holes = r.resume_placeholders || [];
  if (!r.keywords.length) {
    out.innerHTML = `<p class="empty">No keywords were found in that text. Paste the whole
      job post, with its skills list.</p>`;
    return;
  }
  const chip = (cls) => (k, i) => `<li class="${cls}" style="--i:${i}"
    title="Said ${k.count} time${k.count === 1 ? '' : 's'} in the post">${esc(k.word)}${
    k.count > 1 ? ` <span class="meta">\u00d7${k.count}</span>` : ''}</li>`;
  const missing = skills.filter((k) => !k.found);
  const found = skills.filter((k) => k.found);
  /* What they said beside what you say, for the three facts you have an
     answer to. The line it was read from is the row's tooltip. */
  const mine = { 'Hourly rate': profile.rate, Salary: profile.salary, Where: profile.location_pref };
  out.innerHTML = `
    ${holes.length ? `<p class="gap-list"><b>Your resume has ${holes.length} unfilled
      placeholder${holes.length === 1 ? '' : 's'}:</b> ${esc([...new Set(holes)].join(' '))}.
      A screen reads them as text. Put the real figure in, or take the phrase out.</p>` : ''}
    ${r.total ? `<p class="score"><b data-count="${r.percent}">${r.percent}</b>% match
      <span class="meta">${r.found} of ${r.total} skills and tools the post names are in
      your resume</span></p>
    ${meter(r.percent)}
    <h3>Missing from your resume <span class="meta">${missing.length}</span></h3>
    ${missing.length ? `<p class="meta">Most repeated first. Add a word only where it is true
      of you, in the same spelling the post uses.</p>
      <ul class="kw alist">${missing.map(chip('missing')).join('')}</ul>
      ${state.llm.configured ? `<div class="paste-actions">
        <button id="ats-suggest" title="Asks ${esc(state.llm.model)}, on this machine, for resume lines that already show one of these skills in other words">Suggest wording with the local model</button>
        <span class="hint" id="ats-suggest-said"></span></div>
      <div id="ats-suggest-out"></div>` : ''}`
    : '<p class="meta">None. Every skill the post names is in your resume.</p>'}
    <h3>Already there <span class="meta">${found.length}</span></h3>
    <ul class="kw alist">${found.map(chip('found')).join('')}</ul>`
    : '<p class="empty">The post names no skill or tool this check knows.</p>'}
    ${repeated.length ? `<h3>Other words the post repeats or abbreviates
      <span class="meta">${repeated.length}</span></h3>
      <p class="meta">A word said three times or more, or capitals this check does not
      know. Often the client's trade or a team name; sometimes only filler. Not counted
      in the match.</p>
      <ul class="kw alist">${repeated.map((k, i) =>
        chip(k.found ? 'found' : 'missing')(k, i)).join('')}</ul>` : ''}
    ${r.facts.length ? `<h3>What the message says</h3>
      <table class="facts"><thead><tr><th></th><th>They say</th><th>You say</th></tr></thead>
      <tbody>${r.facts.map((f) => `<tr title="${esc(f.line)}"><td>${esc(f.label)}</td>
        <td>${esc(f.value)}</td><td>${esc(mine[f.label] || '')}</td></tr>`).join('')}</tbody>
      </table>` : ''}`;
  if (r.total) countUp(el('#ats-out [data-count]'));
  out.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
};

/* Wording from the model on this machine (src/staffing/tailor.py). The server
   has already dropped any line the model did not copy from the resume; what
   is left still claims one skill each, and the page says so on every row. */
clickById['ats-suggest'] = async (b) => {
  const say = el('#ats-suggest-said');
  b.disabled = true;
  say.textContent = `Asking ${state.llm.model}. A model on this machine can take a minute.`;
  try {
    const r = await api('/api/resume/suggest', {
      method: 'POST', body: JSON.stringify({ job_text: el('#ats-job').value }),
    });
    say.textContent = '';
    el('#ats-suggest-out').innerHTML = r.suggestions.length ? `
      <p class="meta">Wording from ${esc(r.model)}, on this machine. A machine wrote it:
        each line below names a skill your resume does not state today. Use one only where
        it is true of you. Nothing was changed in your resume.</p>
      ${r.suggestions.map((s) => `<div class="suggest">
        ${s.skill ? `<span class="kw"><li class="missing">${esc(s.skill)}</li></span>` : ''}
        <p class="meta">Your line: ${esc(s.line)}</p>
        <p>${copyable(s.rewrite)}</p>
        ${s.adds.length ? `<p class="meta warn">This also adds ${s.adds.map(esc).join(', ')},
          which your resume does not say. Take that out unless it is true.</p>` : ''}
      </div>`).join('')}
      ${r.dropped ? `<p class="meta">${r.dropped} more ${r.dropped === 1 ? 'was' : 'were'} left
        out: the model did not quote a line of your resume, or its wording did not name
        the skill.</p>` : ''}`
      : `<p class="empty">${esc(r.note)}</p>`;
  } catch (e) {
    say.textContent = '';
    throw e;
  } finally { b.disabled = false; }
};

/* For another screen to hand a job post to the check. It draws first, so the
   saved resume text is in its box before the check reads it: pressing the
   button the moment the screen showed found the box still empty. */
export async function checkAgainst(jobText, firm = null) {
  await drawProfile();
  setFirm(firm);
  el('#ats-job').value = jobText;
  await clickById['ats-check']();
}

/* The firm the next check is kept under, or null. Set when you arrive from a
   role or from a firm's record; cleared by its own x, never silently. */
let forFirm = null;
export function setFirm(firm) {
  forFirm = firm;
  el('#ats-firm').hidden = !firm;
  el('#ats-firm').innerHTML = firm ? `This check is kept under <b>${esc(firm.name)}</b>
    <button class="ghost" data-atsnofirm title="Keep the check under no firm">not this firm</button>` : '';
}
click.atsnofirm = () => setFirm(null);

/* Two or three rates as the W2 salary each is roughly worth. The arithmetic
   is the server's (src/staffing/payterms.py); a row with no amount is left out. */
clickById['pay-compare'] = async () => {
  const rates = [...document.querySelectorAll('#pay-rows .pay-row')].map((row) => ({
    pay: row.querySelector('[data-pay]').value.trim(),
    basis: row.querySelector('[data-paybasis]').value,
    terms: row.querySelector('[data-payterms]').value,
  })).filter((x) => x.pay);
  if (!rates.length) return toast('Type at least one amount.', true);
  const r = await api('/api/pay/compare', { method: 'POST', body: JSON.stringify({ rates }) });
  const usd = (n) => `$${Math.round(n).toLocaleString()}`;
  el('#pay-out').innerHTML = `
    <table class="facts"><thead><tr><th>As stated</th><th>Like a W2 salary of</th>
      <th>Below the best</th><th>How</th></tr></thead><tbody>${r.rates.map((o) => `<tr>
        <td>${usd(o.pay)} ${o.basis === 'hourly' ? 'an hour' : 'a year'}, ${esc(o.terms)}</td>
        <td><b>${usd(o.comparable)}</b></td>
        <td>${o.below_top ? usd(o.below_top) : 'the best'}</td>
        <td class="meta">${esc(o.how)}</td></tr>`).join('')}</tbody></table>`;
};

clickById['copy-blurb'] = async () => {
  const blurb = el('[name=blurb]').value.trim();
  if (!blurb) return toast('Nothing to copy — write the blurb first.', true);
  await navigator.clipboard.writeText(blurb);
  toast('Blurb copied.');
};

async function save(form, quiet) {
  const body = {};
  [...form.elements].forEach((f) => {
    if (!f.name) return;
    body[f.name] = f.type === 'checkbox' ? f.checked : f.value;
  });
  try {
    await api('/api/profile', { method: 'PUT', body: JSON.stringify(body) });
    if (!quiet) toast('Saved.');
    el('#me-saved').textContent = `Saved ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
    await drawProfile();
  } catch (err) { toast(err.message, true); }
}

document.addEventListener('submit', async (e) => {
  if (e.target.id !== 'profile-form') return;
  e.preventDefault();
  await save(e.target, false);
});

/* Redesign 15: the form saves itself when a field is left, like Settings. On
   the form, not the document: a field elsewhere is not one of these. */
el('#profile-form').addEventListener('change', () => save(el('#profile-form'), true));
