/* Strategy: this week against its targets, and the plan built from your answers.

   Owns: the scorecard, the plan lines, the daily order and the Playbook links.
   Does not own a number: routes/strategy.py counts them from the same rows the
   other screens show. A card's button goes to the screen where the work is.

   Redesign 14 (2026-12-19): the week's cards are neutral and turn green as
   they fill, red only past the middle of the week with under a quarter done;
   each plan line links to where it is changed; the order of a day is a
   numbered stepper; Read next is a row of cards. */

import { api, el, esc } from '../core.js';

const HALF_WEEK_DAYS = 3.5;
const BEHIND = 0.25;

function card(w, late) {
  const pct = w.target ? Math.min(100, Math.round((w.n / w.target) * 100)) : 0;
  const tone = !w.target ? '' : pct >= 100 ? 'is-done' : late && pct < BEHIND * 100 ? 'is-red' : '';
  return `<button class="stat-card week-card ${tone}" data-goview="${esc(w.where)}"
      title="Go to the screen for this">
    <span>${esc(w.label)}</span><b>${w.n}${w.target ? `<em> / ${w.target}</em>` : ''}</b>
    ${w.target ? `<span class="bar-track"><span class="bar-fill" style="width:${pct}%"></span></span>`
    : '<small>no target set</small>'}
  </button>`;
}

/* Where each plan line is changed: the level and the goal on Settings, the
   work status on Status. A status line is a callout of its own. */
const EDIT = [[/entry|level|senior|staff/i, 'settings', 'Change on Settings'],
  [/goal/i, 'settings', 'Set it on Settings'], [/F-1|OPT|H-1B|sponsor/, 'status', 'Open Status']];
function planLine(p) {
  const hit = EDIT.find(([rx]) => rx.test(p));
  const link = hit ? ` <button class="link-btn" data-goview="${hit[1]}">${hit[2]}</button>` : '';
  return hit && hit[1] === 'status' ? `<div class="callout">${esc(p)}${link}</div>` : `<li>${esc(p)}${link}</li>`;
}

export async function drawStrategy() {
  const r = await api('/api/strategy');
  const days = (Date.now() - new Date(`${r.from}T00:00:00`).getTime()) / 86400000;
  const late = days > HALF_WEEK_DAYS;
  const when = new Date(`${r.from}T12:00:00`).toLocaleDateString([], { month: 'short', day: 'numeric' });
  el('#strategy-week').innerHTML = `<p class="me-sub">Week of ${esc(when)}</p>
    <div class="week-cards">${r.week.map((w) => card(w, late)).join('')}</div>
    <p class="meta">Since Monday ${esc(r.from)}. The applications target is your weekly goal; the
      others are the app's suggestion.</p>`;
  const lines = r.plan.map(planLine);
  el('#strategy-plan').innerHTML = `<div class="me-card"><ul class="plan-lines">${lines
    .filter((x) => x.startsWith('<li')).join('')}</ul>${lines.filter((x) => !x.startsWith('<li')).join('')}</div>`;
  el('#strategy-order').innerHTML = `<ol class="stepper">${r.order.map((o) => `<li>${esc(o)}</li>`).join('')}</ol>`;
  el('#strategy-read').innerHTML = r.read.map((s) => `
    <button class="read-card" data-playbooksection="${esc(s.id)}"><b>${esc(s.title)}</b>
      <span class="meta">In the Playbook</span></button>`).join('');
}
