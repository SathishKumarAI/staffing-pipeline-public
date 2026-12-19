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

/* Redesign 21 (2026-12-19): vertical tabs at the left (Profile, Your day,
   Appearance, Data, Tools); each tab one column of rows, the label and its
   helper on the left and the control on the right. The Status dates are on
   Status alone now: this page links there instead of holding a second copy. */
// [key, label, hint]. Choices come from the server's own lists.
const CHOICES = {
  level: ['Jobs you apply for', 'A title outside this is never kept from a job board.'],
  degree: ['Your highest degree', 'Finished or in progress.'],
  visa: ['Your work status in the US', 'Used by Status, Strategy and the checklist.'],
  theme: ['How the app looks', ''],
  motion: ['Motion', 'Off is the same as your computer asking for less motion.'],
  density: ['Density', 'Compact fits more table rows on a screen.'],
};
// [key, label, hint, input attributes]
const INPUTS = {
  plan_start: ['Your day starts at', 'Your day on Today starts here.', 'type="time"'],
  plan_hours: ['Hours a day for the search', 'Your day fills this many hours.', 'type="number" min="1" max="12" step="0.5"'],
  week_goal: ['Applications a week', '0 is no goal. Today and Strategy measure against it.', 'type="number" min="0" max="99" step="1"'],
};
const NUMBERS = new Set(['plan_hours', 'week_goal', 'unemployed_days']);
const TABS = [['profile', 'Profile'], ['day', 'Your day'], ['look', 'Appearance'], ['data', 'Data'], ['tools', 'Tools']];
let tab = 'profile';

const icon = (id) => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><use href="#${id}"/></svg>`;

const row = (label, hint, control, key = '') => `<div class="set-row"><div><b>${esc(label)}</b>
  ${hint ? `<small>${esc(hint)}</small>` : ''}</div><div class="set-ctl">${control}
  ${key ? `<em class="set-saved" data-savedfor="${key}" aria-live="polite"></em>` : ''}</div></div>`;

function choiceRow(key) {
  const [label, hint] = CHOICES[key];
  return row(label, hint, `<select data-settingfield="${key}" aria-label="${esc(label)}">${Object.entries(state.choices[key] || {})
    .map(([v, l]) => `<option value="${esc(v)}"${state.settings[key] === v ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>`, key);
}

function inputRow(key) {
  const [label, hint, attrs] = INPUTS[key];
  return row(label, hint, `<input ${attrs} data-settingfield="${key}" aria-label="${esc(label)}" value="${esc(state.settings[key])}">`, key);
}

function showTab(name) {
  tab = name;
  document.querySelectorAll('#set-tabs [data-settab]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.settab === name)));
  document.querySelectorAll('#view-settings [data-setpane]').forEach((p) => { p.hidden = p.dataset.setpane !== name; });
}

export async function drawSettingsPage() {
  const s = state.settings;
  el('#set-welcome').innerHTML = s.asked ? ''
    : `<p class="set-welcome">${icon('i-info')} Welcome. Answer what applies; each one is saved
       as you change it, and every screen uses it at once.</p>`;
  el('#set-tabs').innerHTML = TABS.map(([k, label]) =>
    `<button role="tab" data-settab="${k}" aria-selected="${k === tab}">${label}</button>`).join('');
  el('#set-fields').innerHTML = `
    <div data-setpane="profile">${['level', 'degree', 'visa'].map(choiceRow).join('')}
      ${row('Status dates', 'Your program end, OPT card end and unemployment days are kept on Status.',
    '<button class="btn-secondary" data-goview="status">Open Status</button>')}</div>
    <div data-setpane="day" hidden>${Object.keys(INPUTS).map(inputRow).join('')}</div>
    <div data-setpane="look" hidden>${['theme', 'motion', 'density'].map(choiceRow).join('')}</div>`;
  showTab(tab);
  // Opening this page is answering the first-open questions.
  if (!s.asked) await saveSettings({ asked: true });
}

click.settab = (name) => showTab(name);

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
