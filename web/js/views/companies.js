/* The 200-row table: filters, the three inline edits, job boards.

   Owns the search box, the four filter selects, the status count chips, and
   everything in a table row. */

import { api, el, esc, state, toast } from '../core.js';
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

export async function drawCompanies() {
  const p = new URLSearchParams();
  if (el('#q').value) p.set('q', el('#q').value);
  if (el('#f-tier').value) p.set('tier', el('#f-tier').value);
  if (el('#f-verified').value) p.set('verified', el('#f-verified').value);
  if (el('#f-status').value) p.set('status', el('#f-status').value);
  const rows = await api('/api/companies?' + p);

  el('#companies').innerHTML = `
    <thead><tr><th>Company</th><th>Category</th><th>HQ</th><th>Tier</th>
      <th>Priority</th><th>Status</th><th>Notes</th><th>Links</th><th>Open roles</th>
      <th class="row-actions">History</th></tr></thead>
    <tbody>${rows.map((c) => `
      <tr>
        <td><button class="name-btn" data-firm="${c.id}"
            title="Open ${esc(c.name)}'s record">${esc(c.name)}</button> ${c.verified ? '' : `<span class="unverified" role="img"
            title="Not verified yet: check the firm is real before you write to it"
            aria-label="not verified">●</span>`}</td>
        <td>${esc(c.category)}</td>
        <td>${esc(c.hq)}</td>
        <td>${tierSelect(c)}</td>
        <td>${prioritySelect(c)}</td>
        <td>${stageSelect(c)}</td>
        <!-- Yours, not the spreadsheet's: re-import refreshes category and
             website and deliberately leaves this alone, which is only useful if
             there is somewhere to write it. -->
        <td><input data-notes="${c.id}" value="${esc(c.notes)}" size="16"
              title="${esc(c.notes) || 'Your note on this firm — saved on blur, kept through a re-import'}"
              placeholder="…"></td>
        <td>${c.website ? `<a href="${esc(c.website)}" target="_blank">site</a> ` : ''}
            ${c.linkedin ? `<a href="${esc(c.linkedin)}" target="_blank">in</a>` : ''}</td>
        <td data-jobs-out="${c.id}">${c.board_type
          ? `<button data-jobs="${c.id}" class="ghost">${esc(c.board_type)} ▸</button>`
          : `<button data-board="${c.id}" class="ghost">board…</button>`}
          ${!c.board_type && c.board_checked
            // Three states, not two: nobody looked / looked and they name none /
            // found. Without this line the last two read the same, which is the
            // lie the board-slug rule exists to prevent.
            ? `<span class="meta">none named, checked ${esc(c.board_checked)}</span>` : ''}</td>
        <td class="row-actions">
          <button data-log="company:${c.id}" class="ghost">History ▸</button>
          <button data-signal="${c.id}" class="ghost">Signal ▸</button>
        </td>
      </tr>
      <tr><td colspan="10" class="log-cell">
        <div class="log-panel" data-log-out="company:${c.id}" hidden></div>
        <div class="log-panel" data-signal-out="company:${c.id}" hidden></div>
      </td></tr>`).join('')}</tbody>`;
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
