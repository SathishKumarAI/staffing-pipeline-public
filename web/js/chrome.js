/* The shell around the views: the collapsible rail, and the bar that says
   where you are.

   Neither owns any data. They read the DOM the views rendered, which is why
   this is one file beside main.js rather than something every view has to
   remember to call. */

import { click } from './actions.js';
import { api, el, state, toast } from './core.js';

/* Settings: the set-up-once things that used to be four rows of the sidebar. */

click.backup = async () => {
  const r = await api('/api/backup', { method: 'POST' });
  toast(`Backed up. The copy is in ${r.folder}. The newest ${r.kept} are kept.`);
};

/* A button outside the screen list that goes to a screen. It presses the
   screen's own sidebar button, and carries no data-view of its own: the list
   of screens is read from data-view, and a second one would be a second screen. */
click.goview = (view) => document.querySelector(`nav button[data-view="${view}"]`).click();

/* Verified only. About half the spreadsheet's firms were never checked to be
   real. This switch sets the Companies filter to "verified" and keeps it there
   across visits; it hides, it deletes nothing, and the filter on the screen
   can still be changed by hand for one look. */
const VERIFIED_KEY = 'staffing.verifiedOnly';

export function initVerifiedOnly(redraw) {
  const btn = el('#verified-only');
  let on = false;
  try { on = localStorage.getItem(VERIFIED_KEY) === '1'; } catch { /* private mode */ }
  const apply = () => {
    btn.setAttribute('aria-pressed', String(on));
    btn.querySelector('span').textContent = `Unverified firms: ${on ? 'hidden' : 'shown'}`;
    el('#f-verified').value = on ? 'true' : '';
  };
  apply();
  btn.addEventListener('click', async () => {
    on = !on;
    try {
      if (on) localStorage.setItem(VERIFIED_KEY, '1'); else localStorage.removeItem(VERIFIED_KEY);
    } catch { /* ignore */ }
    apply();
    if (redraw) await redraw();
  });
}

const RAIL_KEY = 'staffing.rail.collapsed';

/* --------------------------------------------------------------- the rail */

/** Collapse state survives a reload, because it is a preference about your
 *  screen and having to set it again every morning is the reason people stop
 *  using the button. localStorage is per-browser and never leaves the machine,
 *  like everything else here. */
/* The theme is a setting, chosen on the Settings page (light by default). The
   CSS follows `data-theme`, set by settings.js applyLook. "system" sets
   nothing, so the machine decides, and this keeps following it when it changes
   at sunset: the charts are inline SVG with fills baked in at draw time from
   --chart-N, so a change of the machine's theme must redraw the view. */
export function initTheme(redraw) {
  try {
    window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', async () => {
      if (state.settings.theme === 'system' && redraw) await redraw();
    });
  } catch { /* older browsers: the CSS still switches, the charts wait for a redraw */ }
}

export function initRail() {
  const btn = el('#rail-toggle');
  if (!btn) return;
  let collapsed = false;
  try { collapsed = localStorage.getItem(RAIL_KEY) === '1'; } catch { /* private mode */ }
  apply(collapsed);

  btn.addEventListener('click', () => {
    collapsed = !document.body.classList.contains('rail-collapsed');
    apply(collapsed);
    try { localStorage.setItem(RAIL_KEY, collapsed ? '1' : '0'); } catch { /* ignore */ }
  });

  function apply(on) {
    document.body.classList.toggle('rail-collapsed', on);
    btn.setAttribute('aria-expanded', String(!on));
    const label = on ? 'Show the sidebar' : 'Hide the sidebar';
    btn.title = label;
    btn.setAttribute('aria-label', label);
  }
}

/* -------------------------------------------- tables wider than their frame */

/** Mark a table frame while columns are scrolled underneath its sticky
 *  actions column, so the stylesheet can show an edge there.
 *
 *  The sticky column makes every button reachable, and hides whatever is under
 *  it: on Companies at 1280px that was Notes, the links and Open roles on
 *  every row, with nothing saying so. A frame is marked when it is wider
 *  inside than out and has not been scrolled to its end.
 *
 *  ResizeObserver, not a call from each view: a table changes width when its
 *  view redraws, when the window resizes and when the rail collapses, and no
 *  view should have to remember this. The table element itself survives a
 *  redraw (the views replace its innerHTML), so observing it once is enough. */
export function initOverflow() {
  // 12px, not 1: Companies at 1440px runs 7px over with every control clear of
  // the sticky column, and an edge there would say "more" about cell padding.
  // No column is narrower than this, so nothing real hides inside it.
  const mark = (sc) => sc.classList.toggle('has-more',
    sc.scrollWidth - sc.clientWidth - sc.scrollLeft > 12);
  const ro = new ResizeObserver((entries) =>
    entries.forEach((e) => mark(e.target.closest('.scroll'))));
  document.querySelectorAll('.scroll').forEach((sc) => {
    ro.observe(sc);
    if (sc.firstElementChild) ro.observe(sc.firstElementChild);
    sc.addEventListener('scroll', () => mark(sc), { passive: true });
  });
}

/* ------------------------------------------------------------- the top bar */

const SECTION_SELECTOR = 'h2, h3';

/** The heading you have scrolled to, in the bar, changing as you go.
 *
 *  Reads the last heading whose top has passed under the bar, rather than the
 *  first one intersecting: on a screen where three headings fit at once, "the
 *  first visible" flickers between them on every pixel of scroll and "the one
 *  you have reached" does not.
 *
 *  Recomputed on scroll through rAF, and re-seeded whenever a view redraws,
 *  because the headings are different markup by then.
 */
export function initCrumbs(currentView) {
  const out = el('#crumb-section');
  const sep = el('#crumb-sep');
  if (!out) return () => {};

  let headings = [];
  let last = null;
  let queued = false;

  const collect = () => {
    const section = document.querySelector(`#view-${currentView()}`);
    headings = section && !section.hidden
      ? [...section.querySelectorAll(SECTION_SELECTOR)].filter((h) => h.offsetParent)
      : [];
    last = null;
    update();
  };

  const update = () => {
    queued = false;
    const floor = (el('.topbar')?.getBoundingClientRect().bottom ?? 0) + 8;
    let current = null;
    for (const h of headings) {
      if (h.getBoundingClientRect().top <= floor) current = h;
      else break;
    }
    // Before you reach the first heading there is no section to name, and
    // naming the first one anyway would be a lie about where you are.
    let text = current ? current.textContent.replace(/\s+/g, ' ').trim() : '';
    // A heading that repeats the screen's own name tells you nothing: the bar
    // read "Recruiters > Recruiters" on /contacts, whose first h2 is also the
    // nav label, so the crumb was dead weight until you scrolled past section
    // one (COD-223). Compared against the rendered view name rather than a
    // list of exceptions, so it holds for any screen that grows such a
    // heading later.
    const view = (el('#crumb-view')?.textContent || '').replace(/\s+/g, ' ').trim();
    if (view && text.toLowerCase() === view.toLowerCase()) text = '';
    if (text === last) return;
    last = text;
    sep.hidden = !text;
    out.classList.add('swap');
    setTimeout(() => {
      out.textContent = text;
      out.classList.remove('swap');
    }, 120);
  };

  addEventListener('scroll', () => {
    if (!queued) { queued = true; requestAnimationFrame(update); }
  }, { passive: true });
  addEventListener('resize', collect, { passive: true });

  return collect;          // main.js calls this after every draw
}

/** The view's own name. */
export function setCrumbView(name) {
  const v = el('#crumb-view');
  if (v) v.textContent = name;
}

