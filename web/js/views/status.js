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

export async function drawStatus() {
  const p = await api('/api/status');
  const s = p.settings;
  el('#status-head').innerHTML = `
    <p><b>${esc(p.degree)}</b>, ${esc(p.visa)}.
      <button class="ghost" data-goview="settings">Change degree or status</button></p>
    ${p.student ? '' : `<p class="empty">No F-1 dates apply to ${esc(p.visa)}. The checklist below
      still applies; if you are on F-1, change your status above.</p>`}
    <div class="filters"${p.student ? '' : ' hidden'}>
      <label class="meta">Program end date (I-20)
        <input type="date" data-statusdate="program_end" value="${esc(s.program_end)}"></label>
      <label class="meta">OPT or STEM OPT card ends
        <input type="date" data-statusdate="opt_end" value="${esc(s.opt_end)}"></label>
      <label class="meta">Unemployment days used
        <input type="number" min="0" max="150" step="1" data-statusdate="unemployed_days"
          value="${s.unemployed_days}"></label>
    </div>
    ${p.warnings.map((w) => `<p class="warn-line">${esc(w)}</p>`).join('')}
    <p class="meta">${esc(p.note)}</p>`;
  const limit = p.limit === null ? '' : `
    <div class="stat ${p.left <= 30 ? 'warn' : ''}"><b>${p.left}</b><span>unemployment days left</span>
      <small>of ${p.limit}</small></div>`;
  el('#status-dates').innerHTML = limit + p.rows.map((r) => `
    <div class="stat ${r.date ? '' : 'zero'}"><b>${esc(r.date || 'not set')}</b>
      <span>${esc(r.what)}</span><small>${esc(r.note || when(r.days))}</small></div>`).join('')
    || '<p class="empty">No dates follow from your status. The checklist below still applies.</p>';
  el('#status-items').innerHTML = p.items.map((i) => `
    <li><label class="check"><input type="checkbox" data-statusitem="${esc(i.id)}"
      ${i.done ? 'checked' : ''}> <span>${esc(i.text)}</span></label>
      <small class="meta">${src(i.source)}${i.done ? `, done ${esc(i.done)}` : ''}</small></li>`).join('');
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
