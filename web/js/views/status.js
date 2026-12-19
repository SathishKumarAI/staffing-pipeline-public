/* Status: your work-status dates and the checklist for your stage.

   Owns: the three date boxes (saved as settings), the date cards, the
   warnings and the checklist ticks. Does not own the rules or the dates
   (src/staffing/studentstatus.py), the items' words and sources
   (web/checklist.json), or your degree and status (the Settings page). */

import { api, el, esc, toast } from '../core.js';
import { change } from '../actions.js';
import { saveSettings } from '../settings.js';

const when = (d) => (d === null ? '' : d === 0 ? 'today' : d > 0 ? `in ${d} days` : `${-d} days ago`);

const src = (s) => (s.url
  ? `<a href="${esc(s.url)}" target="_blank" rel="noreferrer">${esc(s.title)}</a>` : esc(s.title));

/* Redesign 16 (2026-12-19): the checklist in groups, by the topic its id
   starts with, each a fold. An unknown prefix lands under "Other". */
const TOPIC = { f1: 'F-1 and CPT', cpt: 'F-1 and CPT', opt: 'OPT and unemployment days',
  stem: 'STEM extension', degree: 'Your degree', h1b: 'H-1B cap', app: 'In this app' };

export async function drawStatus() {
  const p = await api('/api/status');
  const s = p.settings;
  el('#status-head').innerHTML = `
    <div class="board-head"><p class="me-sub">${esc(p.degree)} · ${esc(p.visa)}</p>
      <button class="btn-secondary" data-goview="settings">Change degree or status</button></div>
    ${p.student ? '' : `<p class="empty">No F-1 dates apply to ${esc(p.visa)}. The checklist below
      still applies; if you are on F-1, change your status above.</p>`}
    ${p.warnings.map((w) => `<p class="warn-line">${esc(w)}</p>`).join('')}`;
  // Countdown cards: the unemployment days as a bar, then each date.
  const limit = p.limit === null ? '' : `<div class="stat-card ${p.left <= 30 ? 'is-red' : ''}">
    <span>Unemployment days left</span><b>${p.left}<em> / ${p.limit}</em></b>
    <span class="bar-track"><span class="bar-fill" style="width:${Math.round((p.left / p.limit) * 100)}%"></span></span></div>`;
  el('#status-dates').innerHTML = (limit + p.rows.map((r) => `<div class="stat-card">
      <span>${esc(r.what)}</span><b class="date">${esc(r.date || 'Not set')}</b>
      <small>${esc(r.note || when(r.days))}</small></div>`).join(''))
    || '<p class="empty">No dates follow from your status. The checklist below still applies.</p>';
  el('#status-form').innerHTML = p.student ? `<div class="me-card status-form"><h3>Your dates</h3>
      <label>Program end date (I-20)
        <input type="date" data-statusdate="program_end" value="${esc(s.program_end)}"></label>
      <label>OPT or STEM OPT card ends
        <input type="date" data-statusdate="opt_end" value="${esc(s.opt_end)}"></label>
      <label>Unemployment days used
        <input type="number" min="0" max="150" step="1" data-statusdate="unemployed_days"
          value="${s.unemployed_days}"></label></div>` : '';
  const groups = new Map();
  for (const i of p.items) {
    const topic = TOPIC[i.id.split('-')[0]] || 'Other';
    if (!groups.has(topic)) groups.set(topic, []);
    groups.get(topic).push(i);
  }
  el('#status-items').innerHTML = [...groups].map(([topic, items]) => {
    const done = items.filter((i) => i.done).length;
    return `<details class="status-group" open><summary>${esc(topic)} <span class="meta">${done} of ${items.length}</span></summary>
      <ul class="checklist">${items.map((i) => `
      <li><label class="check"><input type="checkbox" data-statusitem="${esc(i.id)}"
        ${i.done ? 'checked' : ''}> <span>${esc(i.text)}</span></label>
        <small class="meta">${src(i.source)}${i.done ? `, done ${esc(i.done)}` : ''}</small></li>`).join('')}</ul></details>`;
  }).join('');
  el('#status-note').textContent = p.note;
}

change.statusdate = async (input) => {
  const key = input.dataset.statusdate;
  await saveSettings({ [key]: input.type === 'number' ? Number(input.value) : input.value });
  toast('Saved.');
  await drawStatus();
};

change.statusitem = async (box) => {
  await api(`/api/status/items/${encodeURIComponent(box.dataset.statusitem)}`, {
    method: 'PUT', body: JSON.stringify({ done: box.checked }),
  });
  await drawStatus();
};
