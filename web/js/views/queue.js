/* This week: what is due, and what to start.

   Owns the two lists on the first tab and the buttons on them. The draft panel
   that opens under a due task belongs to drafts.js. */

import { api, el, esc, state, tierChip, toast, today } from '../core.js';
import { change, changeById, click, clickById } from '../actions.js';
import { taskCard } from './taskcard.js';
import { drawStats } from '../stats.js';

export async function drawQueue() {
  const tier = el('#q-tier').value;
  const q = await api('/api/queue' + (tier ? `?tier=${tier}` : ''));
  const overdueIds = new Set(q.overdue.map((t) => t.id));
  el('#q-count').textContent = tier
    ? `${q.due.length} due · ${q.suggested.length} to start, tier ${tier} only`
    : '';

  // Same card as Today's, one copy, in taskcard.js. The two things that really
  // differ are passed in: this list is flat, so the date cell has to carry the
  // word "overdue" that Today's headings carry instead.
  el('#due').innerHTML = q.due.length ? q.due.map((t) => taskCard(t, q.kinds, {
    cls: overdueIds.has(t.id) ? 'overdue' : '',
    due: (t.due_date < today() ? 'overdue · ' : '') + t.due_date,
  })).join('') : '<p class="empty">Nothing due. Start a few companies below.</p>';

  el('#suggested').innerHTML = q.suggested.length ? q.suggested.map((c) => `
    <div class="card">
      <input type="checkbox" data-pick="${c.id}" checked>
      ${tierChip(c.tier)}
      <div class="grow">
        <div class="name">${esc(c.name)} ${c.verified ? '' : '<span class="unverified">· unverified, check it first</span>'}</div>
        <div class="meta">${esc(c.category)} · ${esc(c.hq)}</div>
      </div>
      <div class="due">${esc(state.tierLabels[c.tier] || '')}</div>
      ${c.category ? `<button data-exclude="${esc(c.category)}" class="ghost"
        title="Stop suggesting this whole category. Nothing on any company row changes.">Not my field</button>` : ''}
    </div>`).join('') : '<p class="empty">Every company is already in play.</p>';

  // The exclusions live on the week, not in a settings screen: a category you
  // ruled out in March is a decision that gets made again every Monday.
  el('#excluded').innerHTML = q.excluded.length
    ? `<p class="hint">Not suggested any more. Nothing on these companies was
       edited — restoring gives them back exactly as you left them, and anything
       already in play stayed there.</p>` + q.excluded.map((e) => `
      <span class="chip">${esc(e.category)}
        <span class="meta">${e.companies} firm(s)${e.in_play ? `, ${e.in_play} still in play` : ''}</span>
        <button data-restore="${esc(e.category)}" class="ghost">restore</button></span>`).join('')
    : '';
}

// Registered here, but fired from Today as well — so it redraws whatever is on
// screen rather than assuming the queue. A task ticked on Today used to stay
// visible because this redrew a hidden section.
click.done = async (taskId) => {
  await api(`/api/tasks/${taskId}/done`, { method: 'POST' });
  toast('Done. Outreach schedules its one follow-up automatically.');
  await state.redraw();
  await drawStats();
};

/* Registered here beside Done, and for the same reason: the card is drawn on
   Today, on This week and in a firm's record, and whichever is on screen is
   the one to redraw. The day is worked out in LOCAL time, like every other
   date in the app; the server refuses today, the past, and anything past 30
   days, so a wrong sum here is a 400 and not a silently wrong date. */
change.snooze = async (t) => {
  if (!t.value) return;
  const d = new Date();
  d.setDate(d.getDate() + +t.value);
  const until = d.toLocaleDateString('en-CA');
  await api(`/api/tasks/${t.dataset.snooze}/snooze`, {
    method: 'POST', body: JSON.stringify({ until }),
  });
  toast(`Put off to ${until}. The firm's history says so.`);
  await state.redraw();
};

clickById['start-picks'] = async () => {
  const ids = [...document.querySelectorAll('[data-pick]:checked')].map((i) => +i.dataset.pick);
  if (!ids.length) return toast('Nothing checked.', true);
  const r = await api('/api/queue/start', {
    method: 'POST', body: JSON.stringify({ company_ids: ids }),
  });
  toast(`${r.started} companies started · ${r.tasks_created} tasks queued`);
  await drawQueue();
  await drawStats();
};

click.exclude = async (category, b) => {
  // Two-step, like the delete button: this changes what you are shown every
  // week from now on, and one stray click should not do that silently.
  if (b.dataset.armed !== '1') {
    b.dataset.armed = '1';
    b.textContent = `Never suggest "${category}"?`;
    setTimeout(() => { b.dataset.armed = ''; b.textContent = 'Not my field'; }, 5000);
    return;
  }
  const r = await api('/api/exclusions', {
    method: 'POST', body: JSON.stringify({ category }),
  });
  toast(`"${r.category}" will not be suggested again. Nothing was edited; restore it any time.`);
  return drawQueue();
};

clickById['exclude-word-btn'] = async () => {
  const word = el('#exclude-word').value.trim();
  if (!word) return toast('Type one word first.', true);
  if (/\s/.test(word)) return toast('One word only. A whole category is excluded from its row.', true);
  await api('/api/exclusions', { method: 'POST', body: JSON.stringify({ category: word }) });
  el('#exclude-word').value = '';
  toast(`Categories that hold "${word}" will not be suggested. Nothing was edited.`);
  return drawQueue();
};

click.restore = async (category) => {
  await api(`/api/exclusions/${encodeURIComponent(category)}`, { method: 'DELETE' });
  toast(`"${category}" is back in the mix, with your triage untouched.`);
  return drawQueue();
};

changeById['q-tier'] = () => drawQueue();
