/* The imported recruiter CRM: 7,470 people resolved out of 52,220 rows.

   Read-only, and a different database from the pipeline — see src/staffing/crm.py
   for why. The screen's job is to make that number honest rather than
   impressive: most of these records are a bare email address, so the tier chips
   come first and "workable" is the one selected by default.

   Every record can be opened to show where each field came from, what was seen
   of the person, and what the sources disagreed about. A CRM cell you cannot
   trace is one you cannot correct. */

import { api, avatar, copyable, el, esc, toast } from '../core.js';
import { click, changeById } from '../actions.js';
import './copy.js';            // registers the clipboard button

let tier = 'workable';
let sort = 'completeness';

const pct = (x) => `${Math.round((x || 0) * 100)}%`;

// Label, tier key, and the sentence that says what the number means. The
// explanations are the point: "6,848 email only" is a finding, not a failure.
const TIERS = [
  ['Workable', 'workable', 'a name, a firm and a way to reach them'],
  ['Recruiter title', 'recruiters', 'a title that says recruiter, talent or staffing, and a profile or an address; most are your LinkedIn connections'],
  ['Named', 'named', 'somebody put a name to them'],
  ['Has a phone', 'phone', ''],
  ['Posted a role', 'posted', 'seen attached to at least one job post'],
  ['Sources disagree', 'conflicted', 'two files said different things'],
  ['Flagged', 'suspect', 'something about the record looks wrong'],
  ['Impersonation', 'impersonation', 'a brand name writing from a consumer mailbox'],
  ['Email only', 'email_only', 'an address and nothing else'],
  ['Everyone', '', ''],
];

/* Redesign 10 (2026-12-19): name and title in one cell, email and phone in
   one, completeness as a small bar, and the two actions in a row menu. The
   buttons keep their data attributes, so the panels they open are the same. */
function personRow(p) {
  const chip = p.completeness >= 0.66 ? 'ok' : p.completeness >= 0.34 ? 'warn' : 'thin';
  return `
    <tr>
      <td>${p.name ? `<span class="person">${avatar(p.name)}<span>${esc(p.name)}</span></span>`
        : '<span class="unverified">no name</span>'}
        ${p.suspect ? `<span class="flag flag-${esc(p.suspect)}">${
          p.suspect === 'high' ? 'likely fake' : p.suspect === 'medium' ? 'check this' : 'note'
        }</span>` : ''}
        ${p.shared_mailbox ? '<span class="meta">shared mailbox</span>' : ''}
        <span class="sub">${p.title ? esc(p.title) : 'No title on file'}</span></td>
      <td>${esc(p.company)}</td>
      <td><div class="reach">${p.email ? copyable(p.email) : '<span class="meta">No email</span>'}
        ${p.phone ? `<span>${copyable(p.phone)}${p.phone_alt ? ` ${copyable(p.phone_alt)}` : ''}</span>` : ''}</div></td>
      <td>${p.linkedin ? `<a href="${esc(p.linkedin)}" target="_blank" rel="noreferrer" aria-label="LinkedIn profile">in</a>` : ''}</td>
      <td class="num">${p.sightings_n || ''}</td>
      <td><span class="mini-bar ${chip}" title="${p.rows_merged} row(s) merged"><span
        style="width:${pct(p.completeness)}"></span></span> <span class="num">${pct(p.completeness)}</span></td>
      <td class="row-actions"><details class="row-menu"><summary aria-label="Actions">⋯</summary><div class="menu">
        <button data-crmopen="${p.id}">Trace sources</button>
        ${p.name ? `<button data-crmfile="${p.id}">File in Recruiters</button>` : ''}
      </div></details></td>
    </tr>
    <tr><td colspan="7" class="log-cell">
      <div class="log-panel" data-crmout="${p.id}" hidden></div>
    </td></tr>`;
}

export async function drawCrm() {
  const s = await api('/api/crm/stats');
  if (!s.available) {
    // Not the same as empty, and it must not read the same.
    el('#crm-head').innerHTML = `<div class="gap-list"><b>The CRM import has not been built yet.</b>
      <p>Drop the exports in <code>docs/logs_dirs/</code> and run:</p>
      <pre>${esc(s.hint)}</pre>
      <p class="meta">It writes ${esc(s.path)} and reads nothing else. The pipeline
      database is not touched.</p></div>`;
    el('#crm-rows').innerHTML = '';
    el('#crm-tiers').innerHTML = '';
    return;
  }

  /* One card per figure, and each card keeps its sentence. A bare counts strip
     was removed from here once: "6848 EMAIL ONLY" is a tile, and "an address
     and nothing else, a finding, not a failure" is what the number means. The
     paragraph that replaced it held five numbers in one block of prose, and
     the owner could not find any of them (2026-12-12). The card is the number
     you look for with the sentence still under it. */
  const n = (v) => Number(v).toLocaleString();
  /* Redesign 10: one funnel band, rows to people to ready, with the two side
     counts beside it. Each number keeps its sentence, behind its ? (the
     owner could not find numbers in a paragraph, 2026-12-12). */
  const step = (value, label, text, cls = '') => `<div class="funnel-step ${cls}">
    <b>${n(value)}</b><span>${label}</span>
    <span class="q" tabindex="0" role="img" aria-label="${esc(text)}" title="${esc(text)}">?</span></div>`;
  el('#crm-head').innerHTML = `
    <p class="me-sub">From the exports you pasted. Kept separate from your pipeline until you file it.</p>
    <div class="funnel-band">
      ${step(s.rows_read, 'rows read', 'From the exports you pasted. The same recruiter appears in up to a dozen files.')}
      <span class="arrow" aria-hidden="true">→</span>
      ${step(s.people, 'people', 'What those rows came to once the repeats were joined.')}
      <span class="arrow" aria-hidden="true">→</span>
      ${step(s.workable, 'ready to work', 'They have a name, a firm and a way to reach them.', 'is-ok')}
      <div class="funnel-side">
        ${step(s.email_only, 'address only', 'An address and nothing else. That is a finding, not a failure.')}
        ${step(s.derived_company, 'firms from email domains', 'Taken from the part after the @, and labelled so wherever they show. Mail providers and tracking relays are left out.')}
      </div>
    </div>
    ${s.top_companies.length ? `<details><summary>Firms with the most recruiters,
      and the months these postings were seen</summary>
      <div class="crm-cols">
        <ul class="log">${s.top_companies.map((c) => `<li class="log-item">
          <span class="grow">${esc(c.company)}</span>
          <span class="meta">${c.people} people · ${c.posts || 0} posts</span></li>`).join('')}</ul>
        <ul class="log">${s.months.map((m) => `<li class="log-item">
          <span class="grow">${esc(m.month)}</span>
          <span class="meta">${m.n} sighting(s)</span></li>`).join('')}</ul>
      </div></details>` : ''}`;

  // The four used most as a switch; the rest in a More menu (redesign 10).
  const MAIN = ['workable', 'suspect', 'email_only', ''];
  el('#crm-tiers').innerHTML = `<div class="seg" role="group" aria-label="Group">${TIERS
    .filter(([, key]) => MAIN.includes(key)).map(([label, key, why]) => `
    <button data-crmtier="${key}" aria-pressed="${key === tier}" title="${esc(why)}">${esc(label)}</button>`).join('')}</div>
    <select id="crm-more" aria-label="More groups"><option value="">More…</option>${TIERS
    .filter(([, key]) => !MAIN.includes(key)).map(([label, key, why]) =>
      `<option value="${key}" ${key === tier ? 'selected' : ''} title="${esc(why)}">${esc(label)}</option>`).join('')}</select>`;

  const q = el('#crm-q').value;
  const r = await api(`/api/crm?tier=${encodeURIComponent(tier)}&sort=${encodeURIComponent(sort)}`
    + `&q=${encodeURIComponent(q)}&limit=200`);
  // The Workable group with no search is the "ready to work" card above, so
  // its total is not said again; any other group's total is said only here.
  const onCard = tier === 'workable' && !q;
  el('#crm-count').textContent = [
    onCard ? '' : `${r.total.toLocaleString()} in this group`,
    r.total > r.showing ? `first ${r.showing} shown` : '',
  ].filter(Boolean).join(', ');
  // Exports exactly what is filtered on screen, never the whole file: an
  // export that quietly ships 7,470 when you are looking at 517 is how a bare
  // mailing list ends up somewhere it should not be.
  el('#crm-export').href = `/api/crm/export.csv?tier=${encodeURIComponent(tier)}`
    + `&sort=${encodeURIComponent(sort)}&q=${encodeURIComponent(q)}`;
  el('#crm-export').textContent = 'Export these as CSV';
  /* Filing the whole filtered set. One at a time is right for correcting a
     capture and useless for 500 recruiters, which is why they sat in the
     import while Recruiters stayed empty. */
  el('#crm-bulk').hidden = !r.total;
  el('#crm-bulk').dataset.crmbulk = tier;
  el('#crm-bulk').textContent = 'File this group in Recruiters';
  el('#crm-rows').innerHTML = `
    <thead><tr><th>Name</th><th>Company</th><th>Reach</th>
      <th>In</th><th>Posts</th><th>Complete</th><th class="row-actions"></th></tr></thead>
    <tbody>${r.people.length ? r.people.map(personRow).join('')
      : '<tr><td colspan="7" class="empty">Nothing matches that filter.</td></tr>'}</tbody>`;
}

/* ------------------------------------------------------------------ actions */

click.crmtier = (t) => { tier = t; return drawCrm(); };

/* A row menu closes once an item is pressed; on this table, not the document. */
el('#crm-rows').addEventListener('click', (e) => {
  if (e.target.closest('.row-menu .menu button')) e.target.closest('.row-menu').open = false;
});
changeById['crm-more'] = (sel) => { if (sel.value) { tier = sel.value; return drawCrm(); } return null; };

/* Two steps, and the first one is a dry run that reports what would happen.
   This writes hundreds of rows into the database that holds your actual work,
   so it says exactly what it will do before it does any of it. */
click.crmbulk = async (whichTier, b) => {
  if (b.dataset.armed !== '1') {
    const plan = await api('/api/crm/promote', {
      method: 'POST', body: JSON.stringify({ tier: whichTier, dry_run: true }),
    });
    const skipped = Object.entries(plan.skipped)
      .filter(([, n]) => n).map(([k, n]) => `${n} ${k}`).join(', ');
    // Nothing new to file can still mean history to add: the recruiters filed
    // before postings became history get it by pressing this again.
    const hist = plan.would_add_history || 0;
    if (!plan.would_file && !hist) {
      return toast(skipped ? `Nothing new to file — ${skipped}.` : 'Nothing to file.');
    }
    b.dataset.armed = '1';
    b.textContent = plan.would_file
      ? `File ${plan.would_file}?${skipped ? ` (skipping ${skipped})` : ''}`
      : `Add ${hist} postings to history?`;
    setTimeout(() => { b.dataset.armed = ''; drawCrm(); }, 8000);
    return;
  }
  b.disabled = true;
  try {
    const r = await api('/api/crm/promote', {
      method: 'POST', body: JSON.stringify({ tier: whichTier, dry_run: false }),
    });
    const hist = r.history_added ? ` ${r.history_added} past postings added to their history.` : '';
    toast(`${r.filed} filed in Recruiters.${hist} No outreach task was queued for any of them.`);
  } finally {
    b.disabled = false;
    b.dataset.armed = '';
    await drawCrm();
  }
};

/* Move one person out of the pile and into Recruiters, through the same
   POST /api/contacts the bookmarklet and the add form use — one writer, one
   set of rules, including the identity check on the LinkedIn URL. Two steps on
   purpose: the first click arms, because this is the one action here that
   writes to the pipeline database. */
click.crmfile = async (pid, b) => {
  if (b.dataset.armed !== '1') {
    b.dataset.armed = '1';
    b.textContent = 'File in Recruiters?';
    setTimeout(() => { b.dataset.armed = ''; b.textContent = 'File ▸'; }, 5000);
    return;
  }
  const payload = await api(`/api/crm/${pid}/as-contact`);
  const made = await api('/api/contacts', { method: 'POST', body: JSON.stringify(payload) });
  b.dataset.armed = '';
  b.textContent = 'Filed';
  b.disabled = true;
  toast(made.company_name
    ? `${made.name} filed under ${made.company_name}. No outreach task queued.`
    : `${made.name} filed. "${payload.company}" matched no company on your list.`);
};

/** The audit trail for one record: every field's source, what was seen, and
 *  what the files disagreed about. This is what makes the merge correctable. */
click.crmopen = async (pid, b) => {
  const box = (b.closest('section') || document).querySelector(`[data-crmout="${pid}"]`);
  if (!box.hidden) { box.hidden = true; b.textContent = 'Trace ▸'; return; }
  const p = await api(`/api/crm/${pid}`);
  const derived = (src) => (src.startsWith('derived')
    ? ` <span class="meta warn">derived, not stated</span>` : '');
  box.innerHTML = `
    ${p.flags.length ? `<ul class="log flags">${p.flags.map((f) => `
      <li class="log-item flag-row flag-${esc(f.severity)}">
        <span class="flag flag-${esc(f.severity)}">${esc(f.flag)}</span>
        <span class="grow">${esc(f.detail)}</span></li>`).join('')}</ul>` : ''}
    <div class="crm-cols">
      <div>
        <h4>Where each field came from</h4>
        <ul class="log">${p.provenance.map((x) => `<li class="log-item">
          <span class="log-chan">${esc(x.field)}</span>
          <span class="grow">${esc(x.source)}</span>${derived(x.source)}</li>`).join('')}</ul>
        <p class="meta">Merged from ${p.rows_merged} row(s): ${esc(p.sources)}</p>
      </div>
      <div>
        <h4>What the sources disagreed about ${p.conflicts.length
          ? `<span class="n">${p.conflicts.length}</span>` : ''}</h4>
        ${p.conflicts.length ? `<ul class="log">${p.conflicts.map((c) => `
          <li class="log-item"><span class="log-chan">${esc(c.field)}</span>
            <span class="grow">kept <b>${esc(c.kept)}</b>
              <span class="meta">${esc(c.kept_from)}</span><br>
              over <b>${esc(c.dropped)}</b>
              <span class="meta">${esc(c.dropped_from)}</span></span></li>`).join('')}</ul>`
          : '<p class="empty">Nothing was contradicted. Every source that named a field agreed.</p>'}
      </div>
    </div>
    <h4>Seen on ${p.sightings.length} posting(s)</h4>
    ${p.sightings.length ? `<ul class="log">${p.sightings.map((x) => `
      <li class="log-item">
        <span class="log-when">${esc(x.seen_at || 'date unknown')}</span>
        <span class="grow">${x.source_url
          ? `<a href="${esc(x.source_url)}" target="_blank" rel="noreferrer">${esc(x.role || 'role not named')}</a>`
          : esc(x.role || 'role not named')}
          <span class="meta">${[x.location, x.rate, x.job_type, x.work_model, x.client]
            .filter(Boolean).map(esc).join(' · ')}</span></span>
        <span class="meta">${esc(x.source)}</span></li>`).join('')}</ul>`
      : '<p class="empty">No posting was ever attached to this person.</p>'}`;
  box.hidden = false;
  b.textContent = 'Trace ▾';
};

changeById['crm-sort'] = (t) => { sort = t.value; return drawCrm(); };
changeById['crm-q'] = () => drawCrm();

let typing;
el('#crm-q').addEventListener('input', () => {
  clearTimeout(typing);
  typing = setTimeout(drawCrm, 220);
});
