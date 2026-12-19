/* Startup, the nav, and the three document listeners every view registers with.

   Rendering is a full redraw per view — 200 rows is nothing, and a redraw can
   never disagree with the server the way patched-up DOM state can.

   Adding a screen: write `views/<name>.js`, register its actions there, add it
   to VIEWS and DRAW here, and give index.html a `<section id="view-<name>">`
   plus a nav button. Nothing else in this file changes. */

import { api, el, esc, state, toast } from './core.js';
import { change, changeById, click, clickById, match } from './actions.js';
import { drawStats } from './stats.js';
import { initCrumbs, initOverflow, initRail, initTheme, initVerifiedOnly, setCrumbView } from './chrome.js';
import { initNotices, refreshNotices } from './notices.js';
import { initPalette, open as openPalette } from './palette.js';
import { initKeys } from './keys.js';
import { drawToday } from './views/today.js';
import { drawBoard } from './views/board.js';
import { drawQueue } from './views/queue.js';
import { drawReview } from './views/review.js';
import { drawCompanies } from './views/companies.js';
import { drawContacts } from './views/contacts.js';
import { drawPaste } from './views/paste.js';
import { drawCrm } from './views/crm.js';
import { drawRoles } from './views/roles.js';
import { drawJobs, prefill as prefillJob } from './views/jobs.js';
import { drawInsights } from './views/insights.js';
import { drawProfile } from './views/materials.js';
import { drawPlaybook } from './views/playbook.js';
import { drawActivity } from './views/activity.js';
import { drawDocs } from './views/docs.js';
import { drawJournal } from './views/journal.js';
import { drawStatus } from './views/status.js';
import { drawPractice } from './views/practice.js';
import { drawNetwork } from './views/network.js';
import { drawStrategy } from './views/strategy.js';
import { drawSettingsPage } from './views/settingspage.js';
import { loadSettings } from './settings.js';
import { decorateHelp } from './help.js';
import { initHeadIcons } from './headicons.js';
import './views/drafts.js';        // registers actions only; nothing to draw
import { refreshFirm } from './views/firm.js';

const DRAW = {
  today: drawToday,
  journal: drawJournal,
  board: drawBoard,
  queue: drawQueue,
  review: drawReview,
  companies: drawCompanies,
  contacts: drawContacts,
  network: drawNetwork,
  paste: drawPaste,
  crm: drawCrm,
  roles: drawRoles,
  jobs: drawJobs,
  insights: drawInsights,
  strategy: drawStrategy,
  me: drawProfile,
  status: drawStatus,
  practice: drawPractice,
  playbook: drawPlaybook,
  docs: drawDocs,
  activity: drawActivity,
  settings: drawSettingsPage,
};
const VIEWS = Object.keys(DRAW);

let showing = 'today';

/* What the bar calls each screen. The nav button's own label, so the two can
   never disagree — a breadcrumb that names a different thing from the button
   you just pressed is worse than no breadcrumb. */
const viewLabel = (v) =>
  document.querySelector(`nav button[data-view="${v}"] span`)?.textContent.trim() || v;

initRail();
// The rail is icons only below 1440px, which is most laptops, so every screen
// button says its name on hover and to a screen reader.
document.querySelectorAll('nav button[data-view]').forEach((b) => {
  b.title = b.querySelector('span').textContent.trim();
});
initOverflow();
initVerifiedOnly(() => state.redraw && state.redraw());
initNotices(show);
initHeadIcons();
initPalette(show);
initKeys(show, openPalette);
// The day, in the bar: every date on screen is read against it.
el('#crumb-date').textContent = new Date().toLocaleDateString(undefined,
  { weekday: 'short', day: 'numeric', month: 'short' });
const reseedCrumbs = initCrumbs(() => showing);

/* The screen is in the URL, so /board can be reloaded, bookmarked, and pasted
   into a note to yourself. The seven paths are served by the API — see VIEWS in
   constants.py, which this table has to stay in step with; a test compares them.

   `push` is false when the browser moved us (Back/Forward, or the first load):
   pushing then would add the entry we are already standing on and break Back. */
const pathOf = () => location.pathname.replace(/^\/+|\/+$/g, '');

async function show(view, push = true) {
  showing = view;
  if (push && pathOf() !== view) history.pushState({ view }, '', '/' + view);
  document.querySelectorAll('nav button').forEach((b) =>
    b.classList.toggle('active', b.dataset.view === view));
  VIEWS.forEach((v) => (el('#view-' + v).hidden = v !== view));
  setCrumbView(viewLabel(view));
  /* The tab, the history entry and a bookmark's name are all document.title,
     and it had been the static one from index.html on every screen — so the
     ten literal URLs added so a screen could be "reloaded, bookmarked and
     pasted" produced ten bookmarks reading "Staffing pipeline". This finishes
     that feature rather than adding one.
     The label comes from the same nav button the crumb reads, so the tab can
     never name a different screen from the button you pressed; and the screen
     goes FIRST because a narrow tab truncates from the right. */
  document.title = `${viewLabel(view)} · Staffing pipeline`;
  await drawStats(view);
  await DRAW[view]();
  await decorateHelp(view).catch(() => {});   // help is never worth a blank screen
  // The headings only exist once the view has drawn them.
  reseedCrumbs();
  // A screen change is the only moment the underlying counts can have moved,
  // so it is the only moment worth asking. Nothing polls.
  await refreshNotices();
}

window.addEventListener('popstate', () => {
  const v = pathOf();
  show(VIEWS.includes(v) ? v : 'today', false).catch((e) => toast(e.message, true));
});

// Any view can redraw itself after an action without importing this file.
// "Done" lives on two screens; redrawing a fixed one left the ticked task
// sitting on the other.
/* The stats go with it. They were only ever drawn on a SCREEN change, so every
   action that moves a number left the header stating the old one: tick a task
   Done and the bar still said "21 overdue" over a list of 20, drop a recruiter
   and the rail still said 505 over a list of 504. stats.js's own docstring says
   these are "the one thing that should never be stale while you look at a
   screen", and the redraw is exactly the moment they go stale.
   One extra /api/stats per action, against SQLite on loopback. */
state.redraw = async () => {
  await drawStats(showing);
  await DRAW[showing]();
  await decorateHelp(showing).catch(() => {});
  reseedCrumbs();
  // A firm's record open over the screen shows the same data, so it follows.
  await refreshFirm();
};

click.view = (view) => show(view);

/* ------------------------------------------------------- the three listeners */
// Every handler runs inside one try/catch, so a failed request becomes a toast
// wherever it happened rather than an unhandled rejection in the console.
document.addEventListener('click', async (e) => {
  const b = e.target.closest('button');
  if (!b) return;
  try {
    if (b.id && clickById[b.id]) return await clickById[b.id](b, e);
    const hit = match(click, b);
    if (hit) return await hit.run(b.dataset[hit.key], b, e);
  } catch (err) { toast(err.message, true); }
});

document.addEventListener('change', async (e) => {
  const t = e.target;
  try {
    if (t.id && changeById[t.id]) return await changeById[t.id](t, e);
    const hit = match(change, t);
    if (hit) return await hit.run(t, e);
  } catch (err) { toast(err.message, true); }
});

(async () => {
  try {
    // First: theme, motion, level and your day are the same on every screen.
    await loadSettings();
    // Redraws through state.redraw so the inline-SVG charts pick up --chart-N.
    initTheme(() => state.redraw && state.redraw());
    state.statuses = (await api('/api/stats')).statuses_allowed;
    // Never fatal: the whole point of the local model is that the app works
    // without one, so a probe that fails must not take the page down with it.
    state.llm = await api('/api/llm').catch((e) =>
      ({ configured: false, url: '', model: '', detail: e.message }));
    // The URL you arrived on wins; '/' and anything unknown open Today.
    const landing = pathOf();
    /* Three of the bookmark buttons arrive with something after the #: the firm
       to look for, the text you highlighted, or the job you had open. It is in the hash because a
       browser never sends that part to a server, so the text of somebody's
       email signature is not in a request line or a log. Read once, then
       removed from the address, so a reload does not do it again. */
    const arrived = new URLSearchParams(location.hash.slice(1));
    if (location.hash) history.replaceState(null, '', location.pathname);
    if (landing === 'companies' && arrived.get('q')) el('#q').value = arrived.get('q');
    // First open: the Settings page, where the questions are, instead of Today.
    const first = state.settings.asked ? landing : 'settings';
    await show(VIEWS.includes(first) ? first : 'today', false);
    if (first !== landing) history.replaceState(null, '', `/${first}`);
    // Save this job: the form is filled and nothing is saved.
    if (landing === 'jobs' && arrived.get('title')) prefillJob(arrived);
    if (landing === 'paste' && arrived.get('text')) {
      el('#paste-in').value = arrived.get('text');
      // Read it, as if you had pasted and pressed the button. Reading saves
      // nothing: only "File this recruiter" writes.
      el('#paste-read').click();
    }
  } catch (err) {
    // Without this the page just stays empty and looks like a database with
    // nothing in it, which is the one thing it must never be mistaken for.
    document.querySelector('main').innerHTML =
      `<div class="fatal"><h2>The pipeline server did not answer.</h2>
       <p>${esc(err.message)}</p>
       <p class="hint">Start it with
       <code>python -m staffing serve</code>, then reload this page. Your data is
       in the database file, not in this tab — nothing has been lost.</p></div>`;
  }
})();
