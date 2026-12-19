/* Your day: today's work as time blocks, from GET /api/plan.

   Owns: the timeline in Today's #today-focus, its two inputs (start time and
   hours, which are your settings: the same as in Your answers), and which
   block is now.
   Does not own the order or the minutes (src/staffing/dayplan.py) or the task
   cards it points at (today.js, taskcard.js).

   It replaced "Start here", which named one task. The first block is that task,
   so the bar would have said it twice. A block points at its work; it is never
   a second copy of a task card, so a draft panel is never on the screen twice. */

import { api, el, esc, state, toast } from '../core.js';
import { changeById } from '../actions.js';
import { saveSettings } from '../settings.js';

const MAX_HOURS = 12;

const ACTION = {
  task: (b) => `<button class="ghost" data-todayfirst="${b.ref}">Go to it</button>`,
  role: () => '<button class="ghost" data-goview="roles">Roles</button>',
  reach: () => '<button class="ghost" data-goview="contacts">Recruiters</button>',
  practice: () => '<button class="ghost" data-goview="practice">Practice</button>',
  connect: () => '<button class="ghost" data-goview="network">Network</button>',
  break: () => '',
};

function row(b, now) {
  const on = b.start <= now && now < b.end;
  return `<li class="log-item plan-${b.kind}${on ? ' plan-now' : ''}"${on ? ' aria-current="time"' : ''}>
    <span class="log-when">${esc(b.start)} to ${esc(b.end)}</span>
    <span class="grow">${esc(b.label)}<span class="meta">${esc(b.why)}</span></span>
    ${(ACTION[b.kind] || ACTION.break)(b)}
  </li>`;
}

/* `spread` is Today's "Spread the old ones" button, which lives in this bar. */
export async function drawPlan(spread = '') {
  // No start or hours in the request: the server uses your settings.
  const p = await api('/api/plan');
  const s = (k) => (k === 1 ? '' : 's');
  el('#today-focus').innerHTML = `
    <div class="plan-head">
      <p class="focus-label">Your day, ${esc(p.start)} to ${esc(p.ends)}</p>
      <label class="meta">Start <input id="plan-start" type="time" value="${esc(p.start)}"></label>
      <label class="meta">Hours <input id="plan-hours" type="number" min="1" max="${MAX_HOURS}"
        step="0.5" value="${p.hours}"></label>
      ${spread}
    </div>
    ${p.blocks.length ? `<ul class="log plan">${p.blocks.map((b) => row(b, p.now)).join('')}</ul>`
    : '<p class="empty">Nothing to plan today.</p>'}
    ${p.later.length ? `<details class="plan-later"><summary>${p.later.length} more did not
      fit in ${p.hours} hour${s(p.hours)}</summary><ul class="log">${p.later.map((b) => `
      <li class="log-item"><span class="grow">${esc(b.label)}<span class="meta">${esc(b.why)}</span></span></li>`).join('')}
      </ul></details>` : ''}
    <p class="meta plan-pattern">${esc(p.pattern.say)}</p>`;
}

changeById['plan-start'] = async (input) => {
  if (!/^\d{2}:\d{2}$/.test(input.value)) return toast('A start time is like 09:00.', true);
  await saveSettings({ plan_start: input.value });
  await drawPlan(el('#today-focus [data-spread]')?.outerHTML || '');
};

changeById['plan-hours'] = async (input) => {
  const h = Number(input.value);
  if (!(h >= 1 && h <= MAX_HOURS)) return toast(`Hours is a number from 1 to ${MAX_HOURS}.`, true);
  await saveSettings({ plan_hours: h });
  await drawPlan(el('#today-focus [data-spread]')?.outerHTML || '');
};
