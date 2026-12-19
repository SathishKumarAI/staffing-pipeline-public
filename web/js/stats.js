/* The counts strip under the header, and the two selects it fills.

   Not a view — it is drawn on every view change, because the numbers are the
   one thing that should never be stale while you look at a screen. */

import { api, el, esc, state } from './core.js';

export async function drawStats(view) {
  /* The counts strip is about the 200-company pipeline. On the CRM import it
     would sit directly above a second strip counting a different population
     entirely — two rows of big numbers that do not add up to each other is how
     a dashboard starts lying. */
  /* The strip itself is gone from every screen: it was seven unchanging
     figures repeated nine times, above the work that wanted the room. They
     live on Insights now, and the sticky bar keeps the one number that is a
     claim on today. What survives here is the two selects the Companies
     screen fills from the same response. */
  const s = await api('/api/stats');
  /* The top bar used to repeat the overdue count, and the brand line the
     in-play count. Both are the numbers beside Today and Board in the rail
     below, so on every screen each was shown twice, and three times on Today.
     A count has one home: the rail badge. (CLAUDE.md: say it once.) */
  state.tierLabels = s.tier_labels;
  /* The rail says how much is behind each screen, so the number that decides
     where you go next is visible before you go. Overdue is the only one in
     colour: it is the only one that is a claim on today. */
  const n = { today: s.overdue, board: s.in_play, companies: s.companies, contacts: s.contacts };
  document.querySelectorAll('.nav-n').forEach((x) => {
    const v = n[x.dataset.n];
    x.textContent = v || '';
    x.classList.toggle('hot', x.dataset.n === 'today' && v > 0);
    x.title = x.dataset.n === 'today' ? `${v} overdue` : x.dataset.n === 'board' ? `${v} in play` : '';
  });

  const sel = el('#f-field');
  if (sel.options.length === 1) {
    ['it', 'finance', 'healthcare', 'engineering', 'legal', 'marketing', 'hr', 'science']
      .forEach((f) => sel.add(new Option(`Re-tier for: ${f}`, f)));
  }

  // Per-status counts, and the status filter built from the same numbers so it
  // can never offer a status the list does not have.
  const stat = el('#f-status');
  if (stat.options.length === 1) {
    s.statuses_allowed.forEach((x) => stat.add(new Option(x, x)));
  }
  el('#status-counts').innerHTML = Object.entries(s.statuses)
    .map(([name, n]) => `<button role="tab" class="count ${n ? '' : 'zero'}" data-status-filter="${esc(name)}"
        aria-selected="${el('#f-status').value === name}">${esc(name)} <b>${n}</b></button>`).join('');
}
