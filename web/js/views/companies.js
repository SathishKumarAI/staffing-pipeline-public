/* The firm table: filters, stage tabs, and five columns (redesign 06).

   Owns the search box, the filter selects, the stage tabs, everything in a
   table row, and the three chips the firm's record also shows (exported).
   Since 2026-12-19 a row is read, not edited: tier, priority, stage, notes,
   links, the board, History and Signal are in the firm's record, which opens
   from the row as a panel at the right. Ten columns with a text box per row
   made the table wide and noisy, and Priority said "-" on every row. */

import { api, el, esc, state, tierChip, toast } from '../core.js';
import { change, changeById, click } from '../actions.js';
import { drawStats } from '../stats.js';
import './timeline.js';        // registers the History panel's actions
import './research.js';        // registers the Signal panel's actions

/* The three things you set on a firm, as chips. Exported because the firm's
   record shows the same three and must not grow a second copy: the handlers
   below find a control by its data- attribute, wherever it is drawn. */
const chipClass = {
  tier: (v) => `chip tier t${v}`,
  priority: (v) => `chip ${+v ? 'on' : ''}`,
  // Under way is anything between the two ends of the list.
  status: (v) => `chip stage ${v !== state.statuses[0] && v !== state.statuses.at(-1) ? 'on' : ''}`,
};

export const tierSelect = (c) => `<select class="${chipClass.tier(c.tier)}" data-tier="${c.id}"
  title="${esc(state.tierLabels[c.tier] || 'Tier')}" aria-label="Tier">${[1, 2, 3, 4].map((t) =>
    `<option value="${t}" ${c.tier === t ? 'selected' : ''}>T${t}</option>`).join('')}</select>`;

export const prioritySelect = (c) => `<select class="${chipClass.priority(c.priority)}"
  data-priority="${c.id}" title="Priority" aria-label="Priority">${[0, 1, 2, 3].map((n) =>
    `<option value="${n}" ${c.priority === n ? 'selected' : ''}>${n ? `P${n}` : '–'}</option>`).join('')}</select>`;

export const stageSelect = (c) => `<select class="${chipClass.status(c.status)}"
  data-status="${c.id}" title="Stage" aria-label="Stage">${state.statuses.map((s) =>
    `<option ${c.status === s ? 'selected' : ''}>${s}</option>`).join('')}</select>`;

/* The one thing to do next, as a rule you can read: an unverified firm is
   checked first, a firm not started needs a named recruiter, a closed one
   needs nothing, and otherwise the next stage is the step. */
function nextStep(c) {
  if (!c.verified) return 'Verify the firm';
  const i = state.statuses.indexOf(c.status);
  if (i === 0) return 'Find a recruiter';
  if (c.status === state.statuses.at(-1) || i < 0) return '';
  return `Move to ${state.statuses[i + 1]}`;
}

export async function drawCompanies() {
  const p = new URLSearchParams();
  if (el('#q').value) p.set('q', el('#q').value);
  if (el('#f-tier').value) p.set('tier', el('#f-tier').value);
  if (el('#f-verified').value) p.set('verified', el('#f-verified').value);
  if (el('#f-status').value) p.set('status', el('#f-status').value);
  const rows = await api('/api/companies?' + p);

  const on = el('#f-status').value;
  el('#status-counts').querySelectorAll('[data-status-filter]').forEach((b) =>
    b.setAttribute('aria-selected', String(b.dataset.statusFilter === on)));
  el('#companies').innerHTML = `
    <thead><tr><th>Company</th><th>HQ</th><th>Tier</th><th>Stage</th><th>Next step</th></tr></thead>
    <tbody>${rows.length ? rows.map((c) => `
      <tr class="firm-row" data-firmrow="${c.id}">
        <th scope="row"><button class="name-btn" data-firm="${c.id}"
            title="Open ${esc(c.name)}'s record">${esc(c.name)}</button>${c.verified
          ? ' <span class="ok-mark" role="img" aria-label="verified" title="Verified">✓</span>'
          : ''}<span class="sub">${esc(c.category)}</span></th>
        <td>${esc(c.hq)}</td>
        <td>${tierChip(c.tier)}</td>
        <td><span class="badge stage-badge">${esc(c.status)}</span></td>
        <td>${nextStep(c) ? `<button class="link-btn" data-firm="${c.id}">${esc(nextStep(c))}</button>` : ''}</td>
      </tr>`).join('') : '<tr><td colspan="5" class="empty">No firm matches that. Clear a filter, or add firms with Capture.</td></tr>'}</tbody>`;
}

/* ------------------------------------------------------------------ actions */

click.statusFilter = (status) => {
  // clicking the count that is already on clears it, so the chips are a
  // filter rather than a one-way trip
  const f = el('#f-status');
  f.value = f.value === status ? '' : status;
  return drawCompanies();
};

/* "board…" on a row opens the firm's record with the cursor in its job-board
   box. It used to call prompt(): the last native dialog in the app, which
   blocks the page for anything driving the browser, cannot say what a bad
   address did wrong, and loses what you typed when it does. The record is
   firm.js's, reached through the action table like everything else that opens
   it; firm.js imports this file, so importing it back would be a cycle. */
click.board = async (cid) => {
  await click.firm(cid);
  el('#firm-record [data-boardurl]').focus();
};

click.jobs = async (cid, b) => {
  const r = await api(`/api/companies/${cid}/postings`);
  if (!r.configured) return toast('No board set for this firm yet — click “board”.', true);
  toast(r.jobs.length ? `${r.jobs.length} open roles` : 'Board reachable, nothing open.');
  const cell = (b.closest('section') || document).querySelector(`[data-jobs-out="${cid}"]`);
  if (cell) {
    cell.innerHTML = (r.jobs.slice(0, 8).map((j) =>
      `<div><a href="${esc(j.url)}" target="_blank">${esc(j.title)}</a>
       <span class="meta">${esc(j.location || '')}</span></div>`).join('')
      || '<span class="meta">nothing open</span>')
      // Say it before the click, not after a 503. "Score these" that always
      // errors is the same failure as a board that always says nothing open.
      + (r.jobs.length ? (state.llm.configured
        ? `<button data-score="${cid}" class="ghost">Score these ▸</button>`
        : `<span class="meta">No local model answering on
           ${esc(state.llm.url || 'the configured URL')} — start one and reload to
           score these. ${esc(state.llm.detail || '')}</span>`) : '');
  }
};

/* A machine opinion, and it is labelled as one. It reads your materials and the
   role titles, runs on a model on this machine, and writes nothing: the tier is
   a rule you can read, and a number you cannot audit does not get to move it. */
click.score = async (cid, b) => {
  b.disabled = true;
  b.textContent = 'Scoring locally…';
  try {
    const r = await api(`/api/companies/${cid}/score`, { method: 'POST' });
    const sorted = [...r.roles].sort((x, y) => (y.score ?? -1) - (x.score ?? -1));
    b.outerHTML = `
      <div class="scored">
        <p class="meta">Scored by <b>${esc(r.model)}</b> on this machine, against
          ${r.inputs.length} field(s) of My materials: ${r.inputs.map(esc).join(', ')}.
          A machine opinion — it changed nothing.</p>
        ${r.missing.length ? `<p class="draft-missing">Blank in My materials, so it
          scored without them: <strong>${r.missing.map(esc).join(', ')}</strong>.</p>` : ''}
        ${r.not_scored ? `<p class="meta">${r.not_scored} more role(s) on that board
          were not scored — this reads the first ${r.roles.length}.</p>` : ''}
        ${sorted.map((j) => `<div><span class="score">${j.score ?? '–'}</span>
          <a href="${esc(j.url)}" target="_blank">${esc(j.title)}</a>
          <span class="meta">${esc(j.why || '')}</span></div>`).join('')}
      </div>`;
  } catch (err) {
    b.disabled = false;
    b.textContent = 'Score these ▸';
    throw err;                 // main.js turns it into a toast that says what broke
  }
};

// One handler, four columns: which field it is comes from which attribute the
// control carries, and the id is that attribute's value. Only tier and priority
// are numbers — coercing the text ones with + turns a note into NaN.
const NUMERIC = { tier: true, priority: true };
const patchCompany = async (t) => {
  const field = ['tier', 'priority', 'status', 'notes'].find((f) => t.dataset[f] !== undefined);
  const id = t.dataset[field];
  const value = NUMERIC[field] ? +t.value : t.value;
  await api(`/api/companies/${id}`, { method: 'PATCH', body: JSON.stringify({ [field]: value }) });
  // The chip's colour is its value, so it follows the value without a redraw
  // that would drop your place in a 200-row table.
  if (chipClass[field]) {
    t.className = chipClass[field](t.value);
    if (field === 'tier') t.title = state.tierLabels[t.value] || 'Tier';
  }
  toast(`${field} saved`);
  return drawStats();
};
change.tier = patchCompany;
change.priority = patchCompany;
change.status = patchCompany;
// `change` on a text input fires on blur, which is the right moment: saving per
// keystroke is 40 writes for one sentence.
change.notes = patchCompany;

changeById['f-field'] = async (t) => {
  if (!t.value) return;
  const r = await api('/api/retier', { method: 'POST', body: JSON.stringify({ field: t.value }) });
  toast(`${r.retiered} companies re-tiered for ${r.field} (your overrides kept)`);
  t.value = '';
  await drawCompanies();
  return drawStats();
};

/* A row opens the firm's record wherever it is pressed, as the name does. On
   the table, not the document; a button or link in the row keeps its own job. */
el('#companies').addEventListener('click', (e) => {
  const row = e.target.closest('tr[data-firmrow]');
  if (row && !e.target.closest('button, a')) click.firm(row.dataset.firmrow);
});

// 'q' is here as well as on the input listener below: `change` fires when the
// box loses focus, which catches a paste that never triggered a keystroke.
for (const id of ['q', 'f-tier', 'f-verified', 'f-status']) changeById[id] = () => drawCompanies();

// Typing filters as you go; the delay is so 200 rows are not re-fetched per
// keystroke.
let typing;
el('#q').addEventListener('input', () => {
  clearTimeout(typing);
  typing = setTimeout(drawCompanies, 200);
});
