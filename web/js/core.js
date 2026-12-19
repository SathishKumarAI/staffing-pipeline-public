/* The four things every view needs: talk to the API, escape text, find an
   element, say something. Plus the small shared state the server hands down.

   Owns no markup and no view. If you are adding a screen, you import from here;
   nothing here imports a view. */

export const api = async (path, opts) => {
  const r = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...opts });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
};

export const el = (sel) => document.querySelector(sel);

export const esc = (s) => String(s ?? '').replace(/[<>&"]/g, (c) => (
  { '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' }[c]));

export function toast(msg, isError) {
  const t = el('#toast');
  // A modal dialog is in the top layer and covers everything outside it, so a
  // toast left in <body> is painted underneath the record. It goes wherever
  // the top of the page currently is.
  (document.querySelector('dialog[open]') || document.body).append(t);
  t.textContent = msg;
  t.className = 'toast show' + (isError ? ' error' : '');
  setTimeout(() => { t.className = 'toast'; }, 3200);
}

/* A value you will paste somewhere else, with the button that puts it on the
   clipboard. Recruiter emails and phone numbers exist to be pasted into a mail
   client or a dialler, and selecting a table cell by hand drags the row.

   The value rides on the button rather than being looked up again, so a copy
   never disagrees with what is on screen. `label` renders the value itself;
   pass '' for icon-only. */
export const copyable = (value, label = null) => (value
  ? `<span class="copyable">${esc(label === null ? value : label)}<button
       data-copyval="${esc(value)}" class="icon-btn copy-btn"
       title="Copy ${esc(value)}" aria-label="Copy ${esc(value)}"
       ><svg class="ic" viewBox="0 0 24 24"><use href="#i-copy"/></svg></button></span>`
  : '');

/* A person's initials on a disc. First and last word only, so "Asha Nair.K"
   is PP and a one-word name is one letter; a nameless row gets "?" rather than
   an empty disc that reads as a failed image. Hidden from assistive tech: the
   name is right beside it. */
export const avatar = (name) => {
  const w = String(name ?? '').trim().split(/\s+/).filter(Boolean);
  const ini = w.length ? (w[0][0] + (w.length > 1 ? w[w.length - 1][0] : '')) : '?';
  return `<span class="avatar" aria-hidden="true">${esc(ini.toUpperCase())}</span>`;
};

/* Say whether a disclosure button's panel is open. A worded button gets the
   arrow; an icon button keeps its icon and gets `aria-expanded` only. Setting
   textContent on an icon button replaced the icon with the word, so on
   Recruiters the History and Signal icons turned into text after one click and
   never came back. */
export const setOpen = (b, label, open) => {
  b.setAttribute('aria-expanded', String(open));
  if (!b.classList.contains('icon-btn')) b.textContent = `${label} ${open ? '▾' : '▸'}`;
};

/* The chip says T1; the tooltip says what tier 1 means. The labels come from
   the server with the stats, so before that first answer it is the bare chip. */
export const tierChip = (t) => `<span class="tier t${t || 3}"${state.tierLabels[t]
  ? ` title="Tier ${t}: ${esc(state.tierLabels[t])}"` : ''}>T${t || '?'}</span>`;

// en-CA formats as YYYY-MM-DD in LOCAL time. toISOString() is UTC, so every
// evening west of Greenwich it rolled the date forward and painted work due
// today as overdue.
export const today = () => new Date().toLocaleDateString('en-CA');

/* Whole days from a YYYY-MM-DD date to today: positive is past. Both ends are
   parsed as the same midnight, so a daylight-saving change cannot make a day
   23 hours long and round it away. */
export const daysSince = (d) =>
  Math.round((Date.parse(today()) - Date.parse(String(d).slice(0, 10))) / 864e5);

/* "76 days ago", "today", "in 3 days". A date tells you when; this tells you
   how long, which is the thing you were going to work out anyway. Empty for
   anything that is not a date. */
/** Go to a screen and wait until it is the one showing. For a handler that
 *  carries something across: a role's text to the resume check, a firm's name
 *  to the CRM search. It presses the screen's own sidebar button, so the
 *  address, the title and the crumb all follow as they do for a person. */
export async function goTo(view) {
  document.querySelector(`nav button[data-view="${view}"]`).click();
  for (let i = 0; i < 60 && document.querySelector(`#view-${view}`).hidden; i++) {
    await new Promise((done) => setTimeout(done, 50));
  }
}

export const ago = (d) => {
  const n = daysSince(d);
  if (Number.isNaN(n)) return '';
  const days = `${Math.abs(n)} day${Math.abs(n) === 1 ? '' : 's'}`;
  return n === 0 ? 'today' : n > 0 ? `${days} ago` : `in ${days}`;
};

/* Values the server owns and several views read. One object rather than a set of
   exported `let`s: an imported binding cannot be reassigned by the importer, so
   a plain `export let TIER_LABELS` would leave every view holding the empty one
   it saw at load. */
export const state = {
  tierLabels: {},
  statuses: [],
  /* What `/api/llm` said at startup: {configured, url, model, models, detail}.
     Read once rather than per render — it is a probe of a loopback port, and
     the answer only changes when you start or stop the model server. Scoring is
     the one feature with an outside dependency, so the UI has to be able to say
     "nothing is listening" *before* you click, rather than after a 503. */
  llm: { configured: false, url: '', model: '', detail: 'not checked yet' },
  /* Redraw whichever view is on screen. main.js sets this once it knows the
     view table; it lives here so a view can redraw itself after an action
     without importing main.js, which imports every view — that cycle resolves
     at load time in an order nothing should depend on.

     Why it exists at all: "Done" is on two screens now. Hard-wiring it to
     redraw the queue left a task you ticked from Today still sitting there. */
  redraw: async () => {},
};
