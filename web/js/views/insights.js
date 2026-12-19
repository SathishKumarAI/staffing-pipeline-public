/* The numbers, in the one place that is about numbers.

   They used to sit on top of all nine screens: the same seven figures, above
   work that wanted the space, none of them changing because of what you were
   looking at. The sticky bar keeps the only figure that is a claim on today;
   the rest are here.

   Charts are inline SVG drawn from the API. No charting library, and no CDN —
   a script from somebody else's server is a request that says you opened your
   job search, on an app that binds loopback so that nothing leaves.

   The four-colour set below is not the tier palette used elsewhere in the UI:
   that one has a deliberately grey tier 2, which reads as "no data" in a
   chart, and its purple and blue are 1.2 ΔE apart under protanopia — the same
   bar to most readers with the commonest colour blindness. These four were
   checked with the palette validator and pass the lightness band, the chroma
   floor, CVD separation, the normal-vision floor and contrast. Every bar is
   also directly labelled, so identity never rests on colour alone. */

import { api, el, esc } from '../core.js';

/* Read from the stylesheet, not written here, so the THEME owns the palette.
   These are inline SVG fills, so they are baked into the markup at draw time
   and cannot restyle themselves: switching theme has to redraw the view, which
   is what the toggle does. The fallbacks are the dark values, for the one
   moment before the stylesheet has applied. */
const DARK_CAT = ['#3f9e6b', '#3b7fd4', '#c9762a', '#b04a6d'];
const cat = () => {
  const cs = getComputedStyle(document.documentElement);
  return DARK_CAT.map((fallback, i) =>
    cs.getPropertyValue(`--chart-${i + 1}`).trim() || fallback);
};
const fmt = (n) => n.toLocaleString();

/* --------------------------------------------------------------- the marks */

/** Horizontal bars. Length carries magnitude — the one thing length is good at
 *  — so colour is free to carry identity, and each bar says its own number. */
function barChart(rows, { colors, title, note = '' }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  const bars = rows.map((r, i) => {
    const pct = (r.value / max) * 100;
    const c = colors ? colors[i % colors.length] : 'var(--blue)';
    return `
      <div class="bar-row" title="${esc(r.label)}: ${fmt(r.value)}">
        <span class="bar-label">${esc(r.label)}</span>
        <span class="bar-track">
          <span class="bar-fill" style="width:${pct}%;background:${c}"></span>
        </span>
        <span class="bar-value">${fmt(r.value)}</span>
      </div>`;
  }).join('');
  return `<figure class="chart">
    <figcaption>${esc(title)}${note ? ` <span class="meta">${esc(note)}</span>` : ''}</figcaption>
    <div class="bars">${bars}</div>
  </figure>`;
}

/** Eight weeks of finished work. One series, so no legend: the caption names
 *  it. Only the last column is labelled — a number on every bar is noise. */
function weeklyChart(rows, title) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  const cols = rows.map((r, i) => {
    const h = (r.value / max) * 100;
    const last = i === rows.length - 1;
    return `
      <div class="wk" title="week of ${esc(r.label)}: ${fmt(r.value)} finished">
        <span class="wk-bar" style="height:${Math.max(h, r.value ? 4 : 1.5)}%;
          background:${r.value ? cat()[0] : 'var(--surface1)'}"></span>
        <span class="wk-label">${esc(r.label)}</span>
        ${last ? `<span class="wk-value">${fmt(r.value)}</span>` : ''}
      </div>`;
  }).join('');
  const total = rows.reduce((a, r) => a + r.value, 0);
  return `<figure class="chart">
    <figcaption>${esc(title)} <span class="meta">${fmt(total)} in eight weeks</span></figcaption>
    <div class="weeks">${cols}</div>
    ${total ? '' : `<p class="empty">Nothing finished yet. This fills in as you
      tick work off, and an empty chart is the honest picture until then.</p>`}
  </figure>`;
}

/** One proportion, as one bar. A pie of two slices is a bar that got dressed
 *  up, and this one has a headline worth reading on its own. */
function shareChart(part, whole, { title, partLabel, wholeLabel, source = '' }) {
  const pct = whole ? Math.round((part / whole) * 100) : 0;
  return `<figure class="chart">
    <figcaption>${esc(title)}</figcaption>
    <p class="hero"><b>${fmt(part)}</b> <span class="meta">of ${fmt(whole)} · ${pct}%</span></p>
    <span class="bar-track tall">
      <span class="bar-fill" style="width:${pct}%;background:${cat()[1]}"></span>
    </span>
    <p class="meta">${esc(partLabel)} · the rest ${esc(wholeLabel)}</p>
    ${source ? `<p class="meta">${esc(source)}</p>` : ''}
  </figure>`;
}

/* ---------------------------------------------------------------- the view */

/* Who writes back. A rate, by tier and by the channel of your first note,
   counted per firm. Under the server's minimum the bars are counts and the
   caption says a rate would mean nothing yet: three firms are not a pattern. */
function replyCharts(r) {
  // Redesign 13: the card appears once a first note is marked done. Before
  // that it was a card that said there was nothing to show.
  if (!r.wrote) return '';
  const rows = (list) => list.map((x) => (r.enough
    ? { label: `${x.label} (${x.replied} of ${x.wrote})`, value: Math.round(100 * x.replied / x.wrote) }
    : { label: `${x.label}: wrote to ${x.wrote}`, value: x.replied }));
  const note = r.enough ? 'percent of firms written to that replied'
    : `replies so far; a rate needs ${r.min_firms} firms written to, and there are ${r.wrote}`;
  return barChart(rows(r.by_tier), { colors: cat(), title: 'Who writes back, by tier', note })
    + barChart(rows(r.by_channel), { colors: cat(), title: 'Who writes back, by how you wrote', note });
}

export async function drawInsights() {
  const d = await api('/api/insights');

  /* Redesign 13 (2026-12-19): four cards, not eight tiles with tiny labels.
     Verified, overdue and replies are the second line of the card they
     qualify; Finished and Gone quiet are on Today, where they are acted on. */
  const replied = (d.replies.by_tier || []).reduce((n, x) => n + (x.replied || 0), 0);
  const card = (label, n, note, cls = '') => `<div class="stat-card ${cls}"><span>${label}</span>
    <b>${fmt(n)}</b><small>${note}</small></div>`;
  el('#insights-head').innerHTML = `<div class="insight-stats">
    ${card('Companies', d.companies, `${fmt(d.verified)} verified`)}
    ${card('In play', d.in_play, 'started, not closed')}
    ${card('Recruiters filed', d.contacts, `${fmt(replied)} replied`)}
    ${card('Open tasks', d.open_tasks, `${fmt(d.overdue)} overdue`, d.overdue ? 'is-red' : '')}
  </div>`;

  /* A 2 by 2 grid of equal cards. "Stages, by how many firms are in them" is
     gone: the funnel says the same thing better, and the Board says the rest. */
  el('#insights-charts').innerHTML = `
    ${barChart([{ label: 'In play', value: d.funnel.in_play }, ...d.funnel.stages], {
      title: 'Funnel: the furthest stage reached',
      note: d.funnel.in_play
        ? 'the furthest stage each firm in play ever reached, from its history'
        : 'nothing in play yet; this fills in as you start firms',
    })}
    ${barChart(d.tiers, {
      colors: cat(), title: 'Where the firms sit',
      note: 'tier 2 is capped at 20% of any week, by rule',
    })}
    ${weeklyChart(d.weekly, 'Tasks finished, by week')}
    ${d.crm.available ? `<figure class="chart import-card">${shareChart(d.crm.workable, d.crm.people, {
      title: 'Recruiter import quality',
      partLabel: 'have a name, a firm and a way to reach them',
      wholeLabel: `are thinner, ${fmt(d.crm.email_only)} an address alone`,
      // Counted in crm-import.db, a separate read-only file, so it is not the
      // Recruiters filed number above, and it says so.
      source: 'counted in the import, a separate read-only file from your pipeline',
    }).replace(/^\s*<figure[^>]*>|<\/figure>\s*$/g, '')}
      ${d.crm.suspect ? `<p class="meta"><b>${fmt(d.crm.suspect)}</b> carry at least one flag;
        ${fmt(d.crm.impersonation)} name a well-known brand while writing from a consumer
        mailbox. Nothing here is called fake; the reason is on each record.</p>` : ''}
      <button class="link-btn" data-goview="crm">Open CRM import</button></figure>`
    : '<figure class="chart"><figcaption>Recruiter import quality</figcaption><p class="meta">No import read yet.</p><button class="link-btn" data-goview="crm">Open CRM import</button></figure>'}
    ${replyCharts(d.replies)}`;
}
