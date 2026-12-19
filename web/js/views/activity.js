/* Activity: every change made through the app, newest first.

   Owns: drawing /api/activity, the level buttons, the area select, the search.
   Does not own what is logged or how it is worded: src/staffing/activity.py.

   Colour is the level and nothing else: done (green wash), refused (amber
   wash), failed (red wash). Each chip also says its word, so the colour is
   never the only signal. The area is a plain label. */

import { ago, api, el, esc } from '../core.js';
import { changeById, click } from '../actions.js';

let level = null;           // null until the first draw picks: failures first, if any
let tech = false;           // the request and the time taken, behind a switch (redesign 20)
const WORD = { info: 'done', warn: 'refused', error: 'failed' };

// The log is UTC; the screen shows the reader's own clock.
const when = (iso) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? esc(iso)
    : `${d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })} `
      + `${d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' })}`;
};

export async function drawActivity() {
  const p = new URLSearchParams({ limit: '300' });
  if (level === null) {
    const first = await api('/api/activity?limit=1');
    level = first.levels.error ? 'error' : '';
  }
  if (level) p.set('level', level);
  if (el('#act-area').value) p.set('area', el('#act-area').value);
  if (el('#act-q').value.trim()) p.set('q', el('#act-q').value.trim());
  const r = await api(`/api/activity?${p}`);

  const all = Object.values(r.levels).reduce((a, b) => a + b, 0);
  el('#act-levels').innerHTML = [['', 'Everything', all], ['info', 'Done', r.levels.info || 0],
    ['warn', 'Refused', r.levels.warn || 0], ['error', 'Failed', r.levels.error || 0]]
    .map(([key, label, n]) => `<button aria-pressed="${key === level}"
      data-actlevel="${key}">${label} <span class="num">${n.toLocaleString()}</span></button>`).join('');

  const sel = el('#act-area');
  const chosen = sel.value;
  sel.innerHTML = `<option value="">Every part of the app</option>${r.areas.map((a) =>
    `<option value="${esc(a)}"${a === chosen ? ' selected' : ''}>${esc(a)}</option>`).join('')}`;

  // The level buttons carry the totals. This line speaks only when a filter
  // or the limit makes the list differ from them.
  const narrowed = el('#act-area').value || el('#act-q').value.trim();
  el('#act-count').textContent = [
    narrowed ? `${r.total.toLocaleString()} match` : '',
    r.total > r.rows.length ? `first ${r.rows.length} shown` : '',
  ].filter(Boolean).join(', ');
  el('#act-rows').innerHTML = r.rows.length ? `
    <thead><tr><th>When</th><th>Result</th><th>What happened</th><th>Part</th>
      ${tech ? '<th>Request</th><th class="num">Took</th>' : ''}</tr></thead>
    <tbody>${r.rows.map((x) => `<tr class="act-${esc(x.level)}">
      <td title="${esc(when(x.at))} (${esc(x.at)} UTC)">${esc(ago(x.at.slice(0, 10)) || when(x.at))}</td>
      <td><span class="lvl lvl-${esc(x.level)}">${WORD[x.level] || esc(x.level)}</span></td>
      <td class="act-what" title="${esc(x.what)}">${esc(x.what)}</td>
      <td class="meta">${esc(x.area)}</td>
      ${tech ? `<td class="meta"><code>${esc(x.method)} ${esc(x.path)}</code> ${x.status}</td>
      <td class="num">${x.ms} ms</td>` : ''}</tr>`).join('')}</tbody>`
    : `<tbody><tr><td class="empty">${all ? 'No entry matches. Clear the search or pick Everything.'
      : 'Nothing has been changed yet. Each save, task and refresh will be listed here.'}</td></tr></tbody>`;
}

click.actlevel = (key) => { level = key; return drawActivity(); };
changeById['act-tech'] = (box) => { tech = box.checked; return drawActivity(); };
changeById['act-area'] = () => drawActivity();
let typing;
el('#act-q').addEventListener('input', () => {
  clearTimeout(typing);
  typing = setTimeout(drawActivity, 220);
});
