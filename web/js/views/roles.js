/* Roles: open roles from the job boards of the firms in Companies.

   Owns: the refresh loop (one board per request, in order), the search over
   what was kept, a role's description panel, and the hand-off to the resume
   check on My materials.
   Does not own which boards exist (a firm's own record sets its board) or the
   fetch (src/staffing/postings.py). */

import { ago, api, el, esc, goTo, state, toast } from '../core.js';
import { changeById, click, clickById } from '../actions.js';
import { checkAgainst } from './materials.js';
import { saveSettings } from '../settings.js';

const AUTO_KEY = 'staffing.rolesAuto';       // '1' when the daily read is on
const AUTO_DAY_KEY = 'staffing.rolesAutoDay'; // the day it last ran by itself
let busy = false;

function terms() { return el('#roles-terms').value.trim(); }
const stored = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const store = (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } };

export async function drawRoles() {
  if (!el('#roles-terms').dataset.set) {
    // Your words are a setting, so `staffing schedule` reads the same ones.
    el('#roles-terms').value = state.settings.role_terms;
    el('#roles-skip').value = state.settings.role_skip;
    el('#roles-auto').checked = stored(AUTO_KEY) === '1';
    el('#roles-terms').dataset.set = '1';
  }

  const [src, r] = await Promise.all([
    api('/api/roles/sources'),
    api(`/api/roles?q=${encodeURIComponent(el('#roles-q').value)}`
      + `&sort=${encodeURIComponent(el('#roles-sort').value)}&limit=200`),
  ]);
  const n = (v) => Number(v).toLocaleString();
  const fresh = r.roles.filter((x) => x.first_seen === r.today).length;
  el('#roles-head').innerHTML = `<ul class="info-cards">
    <li><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><use href="#i-companies"/></svg>
      <div><p class="info-n"><b>${n(src.sources.length)}</b> job board${src.sources.length === 1 ? '' : 's'}</p>
      <p class="info-t">Firms in Companies that have a board set. A refresh reads each
        board's own published list, one after another.</p></div></li>
    <li><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><use href="#i-roles"/></svg>
      <div><p class="info-n"><b>${n(r.kept)}</b> roles kept</p>
      <p class="info-t">Open roles whose title holds one of your words.
        ${fresh ? `${n(fresh)} of those shown were first seen today.` : ''}</p></div></li>
    ${src.to_add ? `<li><svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><use href="#i-check"/></svg>
      <div><p class="info-n"><b>${n(src.to_add)}</b> employers you can add</p>
      <p class="info-t">Technology employers whose board was checked by hand. They join
        Companies as direct employers, not started.</p>
      <button class="ghost" data-addemployers="1">Add these ${n(src.to_add)}</button></div></li>` : ''}
  </ul>`;
  const btn = el('#roles-refresh');
  if (!busy) {
    btn.disabled = !src.sources.length;
    btn.textContent = src.sources.length ? 'Refresh' : 'No board to read yet';
  }

  /* Redesign 11: a table, filtered by the chips in the browser (the 200 that
     came back are the ones a chip can narrow; the count says when there are
     more). Pressing a title opens the post under its row, as before. */
  const on = new Set([...document.querySelectorAll('#roles-chips [aria-pressed="true"]')].map((b) => b.dataset.rolechip));
  const rows = r.roles.filter((x) => (!on.has('new') || x.first_seen === r.today)
    && (!on.has('remote') || /remote/i.test(x.location || ''))
    && (!on.has('fit') || (x.fit && x.fit.percent >= 80)));
  el('#roles-count').textContent = `${n(rows.length)} shown of ${n(r.total)}`;
  el('#roles-out').innerHTML = rows.length ? `<div class="scroll"><table class="roles-table">
    <thead><tr><th>Role</th><th>Firm</th><th>Location</th><th>Posted</th><th>Match</th><th></th></tr></thead>
    <tbody>${rows.map((x) => `<tr class="role">
      <th scope="row"><button class="name-btn" data-role="${x.id}" aria-expanded="false">${esc(x.title)}</button>
        ${x.first_seen === r.today ? '<span class="tag-new">new today</span>' : ''}
        ${x.task_id ? `<span class="tag-new">${x.applied_at ? `applied ${esc(x.applied_at)}` : 'on your task list'}</span>` : ''}</th>
      <td>${esc(x.company)}</td>
      <td>${esc(x.location || '')}</td>
      <td class="num" title="${esc(String(x.posted || x.first_seen || ''))}">${esc(ago(String(x.posted || x.first_seen || '').slice(0, 10)) || '')}</td>
      <td>${x.fit ? `<span class="mini-bar ${x.fit.percent >= 66 ? 'ok' : x.fit.percent >= 34 ? 'warn' : 'thin'}"
        title="${x.fit.found} of ${x.fit.total} skills the post names are in your resume"><span style="width:${x.fit.percent}%"></span></span>
        <span class="num">${x.fit.percent}%</span>` : '<span class="meta">-</span>'}</td>
      <td>${x.task_id ? '' : `<button class="btn-secondary" data-roletrack="${x.id}">Track</button>`}</td>
    </tr>
    <tr class="role-body-row"><td colspan="6"><div class="role-body" data-roleout="${x.id}" hidden></div></td></tr>`).join('')}
    </tbody></table></div>`
    : `<p class="empty">${r.kept ? 'No kept role says that. Try one word.'
      : src.sources.length ? 'Nothing kept yet. Press Refresh to read the boards.'
        : 'No firm has a job board set. Add the listed employers above, or set one in a firm record.'}</p>`;
  if (!busy && !el('#roles-progress').textContent && r.last_read) {
    el('#roles-progress').textContent = `Boards last read ${r.last_read}.`;
  }

  /* Once a day, and only when you open this screen with the box ticked. The
     day is written down BEFORE the read: a day that keeps no role leaves
     last_read where it was, and without the note this would run for ever. */
  if (el('#roles-auto').checked && !busy && src.sources.length
      && r.last_read !== r.today && stored(AUTO_DAY_KEY) !== r.today) {
    store(AUTO_DAY_KEY, r.today);
    await refreshAll();
  }
}

/* One board per request, in order, saying where it is. A board that does not
   answer is named at the end; the rest still go. */
async function refreshAll() {
  if (busy) return;
  const btn = el('#roles-refresh');
  const t = terms();
  const skip = el('#roles-skip').value.trim();
  if (!t) return toast('Type at least one word to look for in a title.', true);
  // Before the first await: two quick presses both passed a check that was
  // only set true after the sources came back, and two loops ran at once.
  busy = true; btn.disabled = true;
  let sources = [];
  try {
    await saveSettings({ role_terms: t, role_skip: skip });
    ({ sources } = await api('/api/roles/sources'));
  } catch (e) {
    busy = false; btn.disabled = false;
    throw e;
  }
  const failed = []; let kept = 0; let fresh = 0;
  const say = el('#roles-progress');
  for (const [i, s] of sources.entries()) {
    say.textContent = `${i + 1} of ${sources.length}: ${s.name}…`;
    try {
      const r = await api(`/api/roles/refresh/${s.id}`, {
        method: 'POST', body: JSON.stringify({ terms: t, skip }),
      });
      kept += r.kept; fresh += r.new;
    } catch (e) { failed.push(s.name); }
  }
  busy = false;
  say.textContent = `Read ${sources.length - failed.length} of ${sources.length} boards: `
    + `${kept} roles match, ${fresh} new today.`
    + (failed.length ? ` Did not answer: ${failed.join(', ')}.` : '');
  await drawRoles();
}
clickById['roles-refresh'] = () => refreshAll();
changeById['roles-auto'] = (box) => store(AUTO_KEY, box.checked ? '1' : '0');

click.addemployers = async () => {
  const r = await api('/api/roles/employers', { method: 'POST' });
  toast(`Added ${r.added || 0}. Already in Companies: ${(r['already known'] || 0)
    + (r['board filled in'] || 0)}.`);
  await drawRoles();
};

click.role = async (id, b) => {
  // The body sits in the row under the title's row since redesign 11.
  const out = b.closest('.role').nextElementSibling.querySelector('[data-roleout]');
  const open = out.hidden;
  out.hidden = !open;
  b.setAttribute('aria-expanded', String(open));
  if (!open || out.dataset.loaded) return;
  const r = await api(`/api/roles/${id}`);
  out.dataset.loaded = '1';
  out.innerHTML = `
    <div class="role-actions">
      <button class="primary" data-rolecheck="${r.id}">Check my resume against this</button>
      ${r.task_id ? `<span class="meta">${r.applied_at ? `Applied ${esc(r.applied_at)}`
    : 'On your task list'}</span>`
    : `<button data-roletask="${r.id}" title="Adds an Apply task for this role to Today">Add to my tasks</button>`}
      <button data-roletrack="${r.id}"
        title="Keeps this job in Applications, with its stage, your notes and its interview rounds">Track this job</button>
      <button class="ghost" data-firm="${r.company_id}"
        title="The firm's record: its people, its tasks, Start this firm">Open ${esc(r.company)}</button>
      ${/^https:\/\//.test(r.url) ? `<a class="ghost-link" href="${esc(r.url)}" target="_blank"
        rel="noopener noreferrer">Open the post</a>` : ''}
      <span class="meta">first seen ${esc(r.first_seen)}</span>
    </div>
    ${r.description ? `<pre class="role-text">${esc(r.description)}</pre>`
    : '<p class="meta">This board does not send the description in its list. Open the post to read it.</p>'}`;
};

click.roletask = async (id) => {
  const r = await api(`/api/roles/${id}/task`, { method: 'POST' });
  toast(`Apply task added for ${r.company}. It is on Today.`);
  await state.redraw();
};

click.roletrack = async (id) => {
  const j = await api('/api/jobs', { method: 'POST', body: JSON.stringify({ role_id: +id }) });
  toast(`Tracking ${j.title}. It is in Applications.`);
};

/* Hands the description to the check on My materials and presses it. The
   check is that screen's; this only carries the text across. */
click.rolecheck = async (id) => {
  const r = await api(`/api/roles/${id}`);
  if (!r.description) return toast('This role has no description here. Open the post and paste it.', true);
  await goTo('me');
  await checkAgainst([r.title, r.company, '', r.description].join('\n'),
    { id: r.company_id, name: r.company });
  el('#ats-job').scrollIntoView({ block: 'start' });
};

changeById['roles-sort'] = () => drawRoles();

click.rolechip = (_v, b) => {
  const on = b.getAttribute('aria-pressed') !== 'true';
  b.setAttribute('aria-pressed', String(on));
  // The match is only worked out in the best-fit order, so that chip asks for it.
  if (on && b.dataset.rolechip === 'fit') el('#roles-sort').value = 'fit';
  return drawRoles();
};
click.roleskeys = () => el('#roles-keywords').showModal();
click.roleskeysclose = () => el('#roles-keywords').close();
let typing;
el('#roles-q').addEventListener('input', () => {
  clearTimeout(typing);
  typing = setTimeout(drawRoles, 220);
});
