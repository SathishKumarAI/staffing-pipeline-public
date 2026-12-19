/* Strategy: this week against its targets, and the plan built from your answers.

   Owns: the scorecard, the plan lines, the daily order and the Playbook links.
   Does not own a number: routes/strategy.py counts them from the same rows the
   other screens show. A card's button goes to the screen where the work is. */

import { api, el, esc } from '../core.js';

function card(w) {
  const hit = w.target && w.n >= w.target;
  const pct = w.target ? Math.min(100, Math.round((w.n / w.target) * 100)) : 0;
  return `<button class="stat ${hit ? '' : w.target && !w.n ? 'warn' : ''}" data-goview="${esc(w.where)}"
      title="Go to the screen for this">
    <b>${w.n}${w.target ? ` of ${w.target}` : ''}</b><span>${esc(w.label)}</span>
    ${w.target ? `<span class="bar-track"><span class="bar-fill"
      style="width:${pct}%;background:var(--accent)"></span></span>` : '<small>no target set</small>'}
  </button>`;
}

export async function drawStrategy() {
  const r = await api('/api/strategy');
  el('#strategy-week').innerHTML = `<div class="stats">${r.week.map(card).join('')}</div>
    <p class="meta">Since Monday ${esc(r.from)}. The applications target is your weekly goal; the
      others are the app's suggestion.</p>`;
  el('#strategy-plan').innerHTML = `<ul>${r.plan.map((p) => `<li>${esc(p)}</li>`).join('')}</ul>
    ${r.student ? '<p><button class="ghost" data-goview="status">Open Status</button></p>' : ''}`;
  el('#strategy-order').innerHTML = `<ol>${r.order.map((o) => `<li>${esc(o)}</li>`).join('')}</ol>`;
  el('#strategy-read').innerHTML = r.read.map((s) => `
    <button class="ghost" data-playbooksection="${esc(s.id)}">${esc(s.title)}</button>`).join('');
}
