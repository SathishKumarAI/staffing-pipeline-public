/* Settings: every setting on one page, each saved the moment it changes.

   Owns: the page's fields (your answers, the look, your day, the Status dates),
   saving one field on change with a "Saved" line beside it, and the first-open
   welcome. Does not own the defaults or what is allowed
   (src/staffing/settings.py, the one defaults file), or the tools in the list
   below the fields (bookmark buttons, export, backup: their own handlers).

   There is no Save button: a value the server refuses is a toast naming it, and
   the field goes back to the stored value, so the page never shows a setting
   that is not the one in use. */

import { api, el, esc, state, toast } from '../core.js';
import { change, changeById, click } from '../actions.js';
import { saveSettings } from '../settings.js';

// [key, label, hint, icon]. Choices come from the server's own lists.
const CHOICES = [
  ['level', 'Jobs you apply for', 'A title outside this is never kept from a job board.', 'i-roles'],
  ['degree', 'Your highest degree, finished or in progress', '', 'i-playbook'],
  ['visa', 'Your work status in the US', 'Used by Status, Strategy and the checklist.', 'i-status'],
  ['theme', 'How the app looks', '', 'i-theme'],
  ['motion', 'Motion', 'Off is the same as your computer asking for less motion.', 'i-activity'],
];
// [key, label, input attributes, icon]
const INPUTS = [
  ['plan_start', 'Your day starts at', 'type="time"', 'i-today'],
  ['plan_hours', 'Hours a day for the search', 'type="number" min="1" max="12" step="0.5"', 'i-today'],
  ['week_goal', 'Applications a week (0 is no goal)', 'type="number" min="0" max="99" step="1"', 'i-jobs'],
  ['program_end', 'Program end date (from your I-20)', 'type="date"', 'i-status'],
  ['opt_end', 'OPT or STEM OPT card ends', 'type="date"', 'i-status'],
  ['unemployed_days', 'Unemployment days used', 'type="number" min="0" max="150" step="1"', 'i-status'],
];
const NUMBERS = new Set(['plan_hours', 'week_goal', 'unemployed_days']);

const icon = (id) => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><use href="#${id}"/></svg>`;

// A hint is behind an info icon: hold the pointer on it, or focus it, to read it.
const info = (text) => (text ? ` <span class="info-tip" tabindex="0" role="note" title="${esc(text)}"
  aria-label="${esc(text)}">${icon('i-info')}</span>` : '');

function choiceRow([key, label, hint, ic]) {
  const opts = state.choices[key];
  return `<label class="set-field">${icon(ic)}<span>${esc(label)}${info(hint)}</span>
    <select data-settingfield="${key}">${Object.entries(opts).map(([v, l]) => `
      <option value="${esc(v)}"${state.settings[key] === v ? ' selected' : ''}>${esc(l)}</option>`).join('')}
    </select><em class="set-saved" data-savedfor="${key}" aria-live="polite"></em></label>`;
}

function inputRow([key, label, attrs, ic]) {
  return `<label class="set-field">${icon(ic)}<span>${esc(label)}</span>
    <input ${attrs} data-settingfield="${key}" value="${esc(state.settings[key])}">
    <em class="set-saved" data-savedfor="${key}" aria-live="polite"></em></label>`;
}

export async function drawSettingsPage() {
  const s = state.settings;
  el('#set-welcome').innerHTML = s.asked ? ''
    : `<p class="set-welcome">${icon('i-info')} Welcome. Answer what applies; each one is saved
       as you change it, and every screen uses it at once.</p>`;
  // Four groups in two columns: the page was one 1.5-screen column (2026-12-19).
  el('#set-fields').innerHTML = `<div class="two-col">
    <div><h2>You and your search</h2>${CHOICES.slice(0, 3).map(choiceRow).join('')}
      <h2>The look</h2>${CHOICES.slice(3).map(choiceRow).join('')}</div>
    <div><h2>Your day</h2>${INPUTS.slice(0, 3).map(inputRow).join('')}
      <h2>Status dates (F-1)</h2>${INPUTS.slice(3).map(inputRow).join('')}</div></div>`;
  // Opening this page is answering the first-open questions.
  if (!s.asked) await saveSettings({ asked: true });
}

change.settingfield = async (field) => {
  const key = field.dataset.settingfield;
  const value = NUMBERS.has(key) ? Number(field.value) : field.value;
  const note = document.querySelector(`#view-settings [data-savedfor="${key}"]`);
  try {
    await saveSettings({ [key]: value });
    if (note) {
      note.textContent = 'Saved';
      setTimeout(() => { note.textContent = ''; }, 1600);
    }
  } catch (e) {
    field.value = state.settings[key];          // back to the value in use
    toast(e.message, true);
  }
};

/* LinkedIn's data download: read first, then import on a second press. The zip
   is sent as it is (Content-Type application/zip); the server says what it
   holds and adds nothing until `apply=true`. */
let liFile = null;
const liSend = (apply) => api(`/api/linkedin/archive?apply=${apply}`, {
  method: 'POST', headers: { 'Content-Type': 'application/zip' }, body: liFile,
});

function liSummary(r, done) {
  const s = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  const verb = done ? 'added' : 'to add';
  const known = r.recruiters - r.recruiters_new;
  const left = (n) => (n ? `; ${s(n, 'is at a firm', 'are at firms')} not on your list, left out` : '');
  const row = (text) => `<li>${esc(text)}</li>`;
  return `<ul class="li-summary">
    ${row(`${s(r.connections, 'connection', 'connections')} in the file`)}
    ${row(`${s(r.recruiters_new, 'recruiter', 'recruiters')} ${verb} to Recruiters${known ? `; ${known} already there` : ''}`)}
    ${row(`${s(r.follows, 'company', 'companies')} you follow, as a mark on your firms`)}
    ${row(`${s(r.applied_new, 'application', 'applications')} ${verb}${left(r.applied_no_firm)}`)}
    ${row(`${s(r.saved_new, 'saved job', 'saved jobs')} ${verb}${left(r.saved_no_firm)}`)}
  </ul>`;
}

changeById['li-file'] = async (input) => {
  liFile = input.files[0] || null;
  if (!liFile) return;
  const r = await liSend(false);
  el('#li-out').innerHTML = `${liSummary(r)}
    <p class="meta">No task is added and nothing is sent anywhere.</p>
    <button class="primary" data-liimport="1">Import these</button>`;
};

click.liimport = async (_, b) => {
  b.disabled = true;
  try {
    const r = await liSend(true);
    el('#li-out').innerHTML = `<div class="set-welcome">Imported. ${liSummary(r, true)}</div>`;
    toast('LinkedIn data imported.');
  } finally { b.disabled = false; }
};
