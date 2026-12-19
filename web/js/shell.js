/* The sidebar's groups: which row is lit, and the tabs that join screens.

   Owns: NAV_OF (a screen with no sidebar row of its own, and the row that
   stands for it) and TABS (the screens shown as tabs of one place, Library and
   Settings). Does not own the screens' order or names: those are
   constants.VIEWS, the nav in ../index.html and DRAW in main.js.

   The 2026-12-19 redesign (docs/Staffing-pipeline-redesign-prompts.zip, 00)
   keeps every screen's URL and moves four of them off the sidebar:
     Playbook and Docs        one row, "Library", with two tabs
     Activity and CRM import  tabs of Settings
     Paste                    the Capture button at the top of the sidebar
   Their nav buttons stay in index.html, hidden, because the list of screens
   is read from data-view and `g` shortcuts click them. */

const NAV_OF = { docs: 'playbook', activity: 'settings', crm: 'settings', paste: '' };

const TABS = [
  [['playbook', 'Playbook'], ['docs', 'Docs']],
  [['settings', 'Settings'], ['activity', 'Activity'], ['crm', 'CRM import']],
];

/** Light the sidebar row for `view`, or for the row that stands for it. */
export function markNav(view) {
  const row = view in NAV_OF ? NAV_OF[view] : view;
  document.querySelectorAll('nav button[data-view]').forEach((b) =>
    b.classList.toggle('active', b.dataset.view === row));
}

/** Put the tab strip at the top of a screen that is one tab of a place. */
export function drawTabs(view) {
  const tabs = TABS.find((t) => t.some(([v]) => v === view));
  const sec = document.getElementById(`view-${view}`);
  if (!tabs || !sec) return;
  sec.querySelector(':scope > .page-tabs')?.remove();
  // data-goview, never data-view: the list of screens is read from data-view.
  sec.insertAdjacentHTML('afterbegin', `<div class="page-tabs" role="tablist">${tabs.map(([v, name]) =>
    `<button role="tab" data-goview="${v}" aria-selected="${v === view}">${name}</button>`).join('')}</div>`);
}
