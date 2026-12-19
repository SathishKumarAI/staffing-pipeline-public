/* Recruiters: the list, adding one by hand, and each person's history.

   Five hundred rows after one bulk file, so the list is narrowed and ordered
   on the server rather than in the browser — there is no reason to send all of
   them so the page can throw most away.

   Columns are yours to choose. A CRM row has more fields than any one task
   needs: dialling wants a name and a phone, triaging wants the firm and
   whether it matched, and neither wants all nine. The choice is remembered per
   browser, because a layout you have to set again every morning is one you
   stop setting. */

import { ago, api, avatar, copyable, el, esc, state, tierChip, toast } from '../core.js';
import { chipsHtml, pager, reachCell, resetPage, rowMenu, slice, turnPage } from './contactlist.js';
import { change, changeById, click, clickById } from '../actions.js';
import './timeline.js';        // registers the History panel's actions
import './research.js';        // registers the Signal panel's actions
import './copy.js';            // registers the clipboard button
import { initSavedViews } from './savedviews.js';
import { drawPoints } from './points.js';   // also registers the point actions
import { closeRecord, openRecordId, showRecord } from './record.js';
import { initBulk, resetBulk } from './bulk.js';

// v2 since redesign 07: a choice saved for the old nine columns would hide the
// new Reach column from exactly the people who had set one.
const COLS_KEY = 'staffing.contacts.columns.v2';

/* Every column, in the order they are drawn. `always` marks the ones the table
   cannot usefully lose: the person's name, and the actions that operate on the
   row it sits in. */
/* Filled from GET /api/drop-reasons on the first draw. Fetched rather than
   copied, because a reason the picker offers and the API refuses is a dead
   button with a 400 behind it — and the server's list is the one that decides.
   Empty until that lands, which only affects the label shown beside an already
   dropped row, never whether a drop works. */
let DROP_REASONS = {};

// The rows on screen, kept so the record opens from the row it was clicked on
// rather than from a second fetch that could disagree with it.
let ROWS = [];

const COLUMNS = [
  /* The name opens the person's record. Their LinkedIn profile, which the name
     used to link to, is the small "in" beside it, as on the CRM import. */
  { key: 'name', label: 'Recruiter', always: true, cell: (c) => `<span class="person">${
    avatar(c.name)}<button class="name-btn" data-record="${c.id}"
      title="Open ${esc(c.name)}'s record">${esc(c.name)}</button>${c.profile_url
    ? `<a href="${esc(c.profile_url)}" target="_blank" rel="noreferrer">in</a>` : ''}</span>`
    + `<span class="sub">${c.title ? esc(c.title) : 'No title on file'}</span>`
    // A badge, not a column: it says "open Edit, there is more here" and the
    // detail is only useful once you are already looking at the person.
    + (c.extra_points ? `<span class="also-badge"
        title="${c.extra_points} other address(es), number(s) or link(s)"
        >+${c.extra_points}</span>` : '') },
  { key: 'title', label: 'Title', has: (c) => !!c.title, cell: (c) => esc(c.title)
    + (c.kind && c.kind !== 'recruiter'
      ? ` <span class="tag-new">${esc(c.kind.replace('_', ' '))}</span>` : '') },
  { key: 'company', label: 'Firm', has: (c) => !!(c.company_name || c.company_raw),
    cell: (c) => (c.company_name
    ? tierChip(c.tier) + ' ' + esc(c.company_name)
    : c.company_raw ? `${esc(c.company_raw)} <span class="badge warn-badge"
        title="This firm is not in Companies">Not in Companies</span>` : '<span class="meta">—</span>') },
  { key: 'reach', label: 'Reach', has: (c) => !!(c.email || c.phone), cell: reachCell },
  { key: 'email', label: 'Email', has: (c) => !!c.email, cell: (c) => (c.email
    ? copyable(c.email) : '<span class="meta">—</span>') },
  { key: 'phone', label: 'Phone', has: (c) => !!c.phone, cell: (c) => (c.phone
    ? copyable(c.phone) : '<span class="meta">—</span>') },
  { key: 'booking', label: 'Booking', has: (c) => !!c.scheduling_link,
    cell: (c) => (c.scheduling_link
    ? `<a href="${esc(c.scheduling_link)}" target="_blank" rel="noreferrer">book</a>`
    : '<span class="meta">—</span>') },
  { key: 'source', label: 'Source', cell: (c) => `<span class="meta">${esc(c.source)}</span>` },
  // How long ago, with the date itself on hover and in the export.
  { key: 'created', label: 'Captured', cell: (c) =>
    `<span class="when" title="${esc(c.created_at)}">${esc(ago(c.created_at) || c.created_at)}</span>` },
  /* Only ever filled on the drop list, and that is where it earns its column:
     "set aside" without "why" is a decision you cannot review later, which is
     the whole reason the reason is stored at all. */
  { key: 'dropped', label: 'Dropped', has: (c) => !!c.dropped_at,
    cell: (c) => (c.dropped_at
      ? `${esc(c.dropped_at)} <span class="meta">${esc(DROP_REASONS[c.drop_reason]
          || c.drop_reason)}${c.drop_note ? ` — ${esc(c.drop_note)}` : ''}</span>`
      : '<span class="meta">—</span>') },
  { key: 'contact', label: 'Last contact', has: (c) => !!c.last_contact,
    cell: (c) => (c.last_contact ? `${esc(ago(c.last_contact))}
      <span class="meta">${c.last_direction === 'in' ? 'they wrote' : 'you wrote'}</span>` : '') },
  { key: 'location', label: 'Where', has: (c) => !!c.location, cell: (c) => esc(c.location) },
];

/* What a new install shows. `location` is NOT in it: 21 of the 505 real rows
   carry one, so it spent a full column's width saying nothing on 96% of the
   table — on the screen whose right-hand edge was already overflowing. It is
   one click away in the picker, which is the difference between a default and
   a deletion, and a saved choice in localStorage still wins over this list.
   `title` stays despite being empty on 403 of 505: when it IS there it is the
   thing that tells you whether to write to this person at all. */
const DEFAULT_COLS = ['name', 'company', 'reach', 'contact', 'created'];

function chosen() {
  try {
    const saved = JSON.parse(localStorage.getItem(COLS_KEY) || 'null');
    if (Array.isArray(saved) && saved.length) return saved;
  } catch { /* private mode, or something else wrote nonsense there */ }
  return DEFAULT_COLS;
}

function setChosen(keys) {
  try { localStorage.setItem(COLS_KEY, JSON.stringify(keys)); } catch { /* ignore */ }
}

/* Dropping someone, with the why attached.

   Two fields and a button rather than a confirm(): a native dialog blocks the
   page for anything driving the browser, and more importantly a drop is not a
   yes/no — the reason is the point. Delete is still the icon next to it, and
   still arms twice, because THAT one is the irreversible one. */
function dropForm(c) {
  return `<div class="log-form" data-dropform="${c.id}">
    <span class="meta">Drop ${esc(c.name)} — everything about them is kept, and
      they stay on work you have already started.</span>
    <select data-dr="reason" aria-label="Why">
      ${Object.entries(DROP_REASONS).map(([k, label]) =>
        `<option value="${esc(k)}">${esc(label)}</option>`).join('')}
    </select>
    <input data-dr="note" placeholder="Anything worth remembering (optional)" size="30">
    <button data-dropgo="${c.id}" data-name="${esc(c.name)}">Drop</button>
  </div>`;
}

/* Correcting a row, prefilled from the row itself rather than a second fetch.
   The company is a name, not an id: it goes through the same `match_company()`
   the bookmarklet and the add form use, which is the whole point — the
   commonest correction is a firm the capture could not match. */
const editForm = (c) => `
  <div class="log-form" data-editc-form="${c.id}">
    <input data-e="name" value="${esc(c.name)}" placeholder="Name" size="18">
    <input data-e="title" value="${esc(c.title)}" placeholder="Title" size="18">
    <input data-e="company" value="${esc(c.company_name || c.company_raw)}"
      placeholder="Company, matched against your list" size="24">
    <input data-e="location" value="${esc(c.location)}" placeholder="Where" size="14">
    <input data-e="email" value="${esc(c.email)}" placeholder="Email" size="22">
    <input data-e="phone" value="${esc(c.phone)}" placeholder="Phone" size="14">
    <input data-e="scheduling_link" value="${esc(c.scheduling_link)}"
      placeholder="Their booking link (optional)" size="26">
    <input data-e="profile_url" value="${esc(c.profile_url)}"
      placeholder="https://www.linkedin.com/in/… (optional)" size="30">
    <input data-e="notes" value="${esc(c.notes)}" placeholder="Notes" size="24">
    <button data-saveedit="${c.id}" class="primary">Save</button>
  </div>
  <p class="hint">A company that matches nothing is kept as typed and shown as
    unmatched. It is not blanked, and no task is queued either way. Change the
    firm and the move is written to their history, with the address they are
    leaving kept below as <em>old</em>.</p>
  <div class="points" data-points="${c.id}"></div>`;

/* The picker says how full each column actually is, counted from the rows on
   screen — so choosing one is an informed click rather than a guess.
   It matters here more than on most tables: Title is blank on 403 of the 505
   real rows and Where on 484, and the table gives neither of them a smaller
   column for being empty. Counting what is in front of you costs one pass over
   rows already fetched, and it respects the current filter, which is the
   honest denominator: "3 of 12 shown" is the question you are actually asking.
   `has` is the field test; a column without one is not countable (Recruiter is
   always on, Source is never blank) and simply says nothing. */
function drawColumnPicker(rows) {
  const on = new Set(chosen());
  const fill = (col) => {
    if (!col.has || !rows.length) return '';
    const n = rows.filter(col.has).length;
    return `<span class="meta">${n} of ${rows.length}</span>`;
  };
  el('#c-columns-list').innerHTML = COLUMNS.map((col) => `
    <label class="col-toggle">
      <input type="checkbox" data-col="${col.key}" ${on.has(col.key) ? 'checked' : ''}
        ${col.always ? 'disabled' : ''}>
      <span>${esc(col.label)}</span>
      ${col.always ? '<span class="meta">always</span>' : fill(col)}
    </label>`).join('')
    + '<button id="c-columns-reset" class="ghost">Reset to default</button>';
}

export async function drawContacts() {
  // Once per session. A failure here must not take the screen down: it only
  // costs the labels beside already-dropped rows, and the raw key still shows.
  if (!Object.keys(DROP_REASONS).length) {
    DROP_REASONS = await api('/api/drop-reasons').catch(() => ({}));
  }
  const q = el('#c-q').value;
  const sort = el('#c-sort').value;
  const filter = el('#c-filter').value;
  const rows = await api(`/api/contacts?q=${encodeURIComponent(q)}`
    + `&sort=${encodeURIComponent(sort)}&filter=${encodeURIComponent(filter)}`);

  ROWS = rows;
  const keys = chosen();
  /* The drop list always shows why, whatever your column choice is. Asking for
     the people you set aside and being shown no reason is the list answering a
     different question from the one you asked — and "why did I set this person
     aside" is the only reason the reason is stored. It is not written into your
     saved columns: leave the filter and your own choice is back, untouched. */
  const forced = filter === 'dropped' ? ['dropped'] : [];
  const cols = COLUMNS.filter((c) => c.always || keys.includes(c.key)
                                     || forced.includes(c.key));
  const span = cols.length + 2;      // the tick column and the actions column
  el('#c-chips').innerHTML = chipsHtml(filter, rows.length);
  const shown = slice(rows);
  el('#c-pager').innerHTML = pager(rows.length);
  /* Exports exactly what is filtered on screen, never the whole table — the
     rule /crm already lives by, and it is what makes the drop list a backup
     rather than a hiding place: with the Dropped filter on, this is a file of
     the people you set aside, carrying the date, the reason and your note. The
     link says which, because "Export as CSV" over a filtered list is the kind
     of button people press expecting everything. */
  const dropped = filter === 'dropped';
  const link = el('#c-export');
  link.href = `/api/contacts/export.csv?q=${encodeURIComponent(q)}`
    + `&sort=${encodeURIComponent(sort)}&filter=${encodeURIComponent(filter)}`;
  link.textContent = dropped
    ? 'Export the set-aside as CSV'
    : 'Export CSV';
  drawColumnPicker(rows);

  el('#contacts').innerHTML = `
    <thead><tr><th class="sel"><input type="checkbox" id="c-sel-all"
        aria-label="Select every recruiter shown"></th>${cols.map((c) =>
      `<th>${esc(c.label)}</th>`).join('')}<th class="row-actions"></th></tr></thead>
    <tbody>${rows.length ? shown.map((c) => `
      <tr>
        <td class="sel"><input type="checkbox" data-sel="${c.id}"
          aria-label="Select ${esc(c.name)}"></td>
        ${cols.map((col) => `<td>${col.cell(c)}</td>`).join('')}
        <td class="row-actions">${rowMenu(c)}</td>
      </tr>
      <tr><td colspan="${span}" class="log-cell">
        <div class="log-panel" data-log-out="contact:${c.id}" hidden></div>
        <div class="log-panel" data-signal-out="contact:${c.id}" hidden></div>
        <div class="log-panel" data-editc-out="${c.id}" hidden>${editForm(c)}</div>
        <div class="log-panel" data-dropc-out="${c.id}" hidden>${dropForm(c)}</div>
      </td></tr>`).join('')
      : `<tr><td colspan="${span}" class="empty">Nobody matches that. The
         bookmarklet, the Paste screen and the CRM import all file people
         here.</td></tr>`}</tbody>`;

  // New rows mean new checkboxes: the selection starts again.
  resetBulk();

  // An open record shows this list's data, so it is redrawn with the list. If
  // the person left the list - dropped, deleted, filtered out - it closes.
  const open = openRecordId();
  if (open !== null) {
    const c = rows.find((x) => x.id === open);
    if (c) await showRecord(c); else closeRecord();
  }
}

click.record = (id) => showRecord(ROWS.find((c) => c.id === +id));

initBulk(() => ROWS, () => DROP_REASONS);

/* ------------------------------------------------------------------ actions */

const fresh = () => { resetPage(); return drawContacts(); };
for (const id of ['c-sort', 'c-filter', 'c-q']) changeById[id] = fresh;
let typing;
el('#c-q').addEventListener('input', () => {
  clearTimeout(typing);
  typing = setTimeout(fresh, 220);
});

// A chip is the same value as the More filters select, so the two agree.
click.cchip = (v) => { el('#c-filter').value = v; return fresh(); };
click.cpage = (by) => { turnPage(+by); return drawContacts(); };
clickById['c-add-open'] = () => {
  const fold = el('#view-contacts .fold-add');
  fold.open = true;
  fold.scrollIntoView({ block: 'start', behavior: 'smooth' });
  fold.querySelector('[name="name"]').focus();
};

/* The ⋯ menu: one open at a time, and it closes once an item is pressed. On
   the table, not the document: it is this list's menu and nobody else's. */
el('#contacts').addEventListener('toggle', (e) => {
  if (!e.target.open || !e.target.matches('.row-menu')) return;
  el('#contacts').querySelectorAll('.row-menu[open]').forEach((d) => { if (d !== e.target) d.open = false; });
}, true);
el('#contacts').addEventListener('click', (e) => {
  if (e.target.closest('.row-menu .menu button')) e.target.closest('.row-menu').open = false;
});

change.col = () => {
  // Disabled boxes report unchecked, so the always-on columns are read back
  // from `disabled` rather than from `checked`.
  const keys = [...document.querySelectorAll('[data-col]')]
    .filter((i) => i.checked || i.disabled)
    .map((i) => i.dataset.col);
  setChosen(keys);
  return drawContacts();
};

clickById['c-columns-reset'] = () => { setChosen(DEFAULT_COLS); return drawContacts(); };

// A saved view is these four controls, read and written in one place each.
initSavedViews(
  () => ({ q: el('#c-q').value, sort: el('#c-sort').value,
    filter: el('#c-filter').value, cols: chosen() }),
  (v) => {
    el('#c-q').value = v.q;
    el('#c-sort').value = v.sort;
    el('#c-filter').value = v.filter;
    setChosen(v.cols);
    return drawContacts();
  },
);

clickById['add-contact'] = async () => {
  const form = el('#contact-form');
  const val = (n) => form.querySelector(`[name="${n}"]`).value.trim();
  if (!val('name')) return toast('A contact needs a name.', true);
  await api('/api/contacts', {
    method: 'POST',
    body: JSON.stringify({
      name: val('name'), title: val('title'), company: val('company'),
      location: val('location'), profile_url: val('profile_url'), notes: val('notes'),
      email: val('email'), phone: val('phone'), scheduling_link: val('scheduling_link'),
    }),
  });
  form.reset();
  toast('Filed. No outreach task queued, because you have already spoken to them.');
  await drawContacts();
};

/* Scoped to the button's own <section> like every other panel in the app: a
   bare document lookup is how the History panel opened the wrong view's copy. */
/* Scoped to the clicking button's own <section>, like every other panel here.
   A bare document.querySelector('[data-dropc-out=…]') opens whichever view sits
   higher in index.html, and the click looks dead. This repo has paid for that
   one three times — History, Signal and click.draft. */
click.dropc = (pid, b) => {
  const box = (b.closest('section') || document).querySelector(`[data-dropc-out="${pid}"]`);
  box.hidden = !box.hidden;
};

click.dropgo = async (pid, b) => {
  const form = (b.closest('section') || document).querySelector(`[data-dropform="${pid}"]`);
  const field = (k) => form.querySelector(`[data-dr="${k}"]`).value;
  await api(`/api/contacts/${pid}/drop`, {
    method: 'POST',
    body: JSON.stringify({ reason: field('reason'), note: field('note').trim() }),
  });
  // Says where they went, because the row is about to vanish from this list and
  // a row that disappears with no explanation reads as a delete.
  toast(`${b.dataset.name} dropped. Nothing was deleted — find them under
         "Dropped" in the filter, and Restore puts them back.`);
  // redraw, not drawContacts: the header's recruiter count has just moved too,
  // and a list saying 504 under a rail saying 505 is the same disagreement the
  // 505-vs-511 pair on /insights was.
  await state.redraw();
};

click.restorec = async (pid, b) => {
  await api(`/api/contacts/${pid}/restore`, { method: 'POST' });
  toast(`${b.dataset.name} is back on the list, exactly as they were.`);
  await state.redraw();
};

click.editc = (pid, b) => {
  const box = (b.closest('section') || document).querySelector(`[data-editc-out="${pid}"]`);
  box.hidden = !box.hidden;
  // Fetched when the panel opens rather than with the list: 505 rows would be
  // 505 extra queries to draw a table that shows none of this.
  if (!box.hidden) drawPoints(pid, box.querySelector(`[data-points="${pid}"]`));
};

click.saveedit = async (pid, b) => {
  const wrap = b.closest('.log-form');
  const val = (f) => wrap.querySelector(`[data-e="${f}"]`).value.trim();
  if (!val('name')) return toast('A contact needs a name.', true);
  const r = await api(`/api/contacts/${pid}`, {
    method: 'PATCH',
    body: JSON.stringify({
      name: val('name'), title: val('title'), company: val('company'),
      location: val('location'), profile_url: val('profile_url'), notes: val('notes'),
      email: val('email'), phone: val('phone'), scheduling_link: val('scheduling_link'),
    }),
  });
  toast(r.company_name ? `Saved — matched to ${r.company_name}.`
    : val('company') ? `Saved. "${val('company')}" matched nothing on your list.`
      : 'Saved.');
  await drawContacts();
};

click.delc = async (pid, b) => {
  // Two steps rather than window.confirm(): a native dialog freezes the page
  // for anything driving the browser, and this is reversible in the sense that
  // matters — the person's tasks survive it.
  if (b.dataset.armed !== '1') {
    b.dataset.armed = '1';
    b.classList.add('armed');
    b.title = `Really delete ${b.dataset.name}?`;
    setTimeout(() => {
      b.dataset.armed = '';
      b.classList.remove('armed');
      b.title = `Delete ${b.dataset.name}`;
    }, 4000);
    return;
  }
  const r = await api(`/api/contacts/${pid}`, { method: 'DELETE' });
  toast(r.tasks_kept
    ? `${b.dataset.name} deleted. ${r.tasks_kept} task(s) kept, now unnamed.`
    : `${b.dataset.name} deleted.`);
  await drawContacts();
};
