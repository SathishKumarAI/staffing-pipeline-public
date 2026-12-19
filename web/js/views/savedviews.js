/* Saved views on Recruiters: a named search, filter, sort and column set.

   "Has a phone, by company, with the Where column" is a question you ask more
   than once, and setting four controls to ask it again is why people stop
   asking. Ashby and Attio both keep these beside the table; so does this.

   Kept in localStorage, beside the column choice the table already keeps
   there: it is a preference about your screen, per browser, and it never
   leaves the machine. Nothing here knows what a recruiter is. contacts.js
   hands over two functions, `read` (the controls as they stand) and `apply`
   (set them and redraw), so this file imports no view and there is no cycle.

   A view stores the filter and sort by KEY. If a key is ever renamed, applying
   an old view gets the API's 400 as a toast, which is the allow-list rule
   doing its job, not a bug here. */

import { el, esc, toast } from '../core.js';
import { click, clickById } from '../actions.js';

const KEY = 'staffing.contacts.views';
let read = () => ({});
let apply = async () => {};

function load() {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || '[]');
    return Array.isArray(v) ? v : [];
  } catch { return []; }       // private mode, or something else wrote nonsense
}

function store(views) {
  try { localStorage.setItem(KEY, JSON.stringify(views)); } catch { /* ignore */ }
}

const summary = (v) => [v.q && `"${v.q}"`, v.filter, v.sort, `${v.cols.length} columns`]
  .filter(Boolean).join(', ');

function draw() {
  const views = load();
  el('#c-views-list').innerHTML = (views.length ? views.map((v, i) => `
    <div class="view-row">
      <button class="pal-row" data-viewapply="${i}"><span>${esc(v.name)}</span>
        <span class="meta">${esc(summary(v))}</span></button>
      <button class="icon-btn danger" data-viewdel="${i}" title="Delete the view ${esc(v.name)}"
        aria-label="Delete the view ${esc(v.name)}"
        ><svg class="ic" viewBox="0 0 24 24"><use href="#i-trash"/></svg></button>
    </div>`).join('')
    : `<p class="empty">No saved views yet. Set the search, filter, sort and
       columns the way you want them, then name the view here.</p>`)
    + `<div class="log-form">
         <input id="c-view-name" placeholder="Name this view" size="18" maxlength="40">
         <button id="c-view-save">Save view</button>
       </div>`;
}

clickById['c-view-save'] = () => {
  const name = el('#c-view-name').value.trim();
  if (!name) return toast('Give the view a name.', true);
  // Same name replaces: saving "Phone list" twice is an update, not a second one.
  const views = load().filter((v) => v.name !== name);
  views.push({ name, ...read() });
  store(views);
  draw();
  toast(`Saved the view "${name}".`);
};

click.viewapply = async (i) => {
  const v = load()[+i];
  if (!v) return;
  el('#c-views').open = false;
  await apply(v);
  toast(`Showing "${v.name}".`);
};

click.viewdel = (i) => {
  const views = load();
  const [gone] = views.splice(+i, 1);
  store(views);
  draw();
  if (gone) toast(`Deleted the view "${gone.name}". The recruiters are untouched.`);
};

export function initSavedViews(readNow, applyView) {
  read = readNow;
  apply = applyView;
  draw();
}
