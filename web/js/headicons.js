/* An icon before each section heading and each common button, the same on
   every screen.

   Owns: which heading gets which icon (ICONS, keyed by the heading's exact
   words) and putting it there after a screen draws. Does not own the icons
   themselves (the <symbol>s in index.html) or the headings (index.html and
   the views). A button handler that rewrites its own text drops the icon, and
   the observer below puts it back when the text is one in the table again.

   The icon is added at run time, not written into index.html, because the
   tests read a heading's text from the file and help.js matches it exactly;
   an <svg> holds no text, so the top bar's crumb and the help still read the
   words alone. A heading not in the table gets no icon, never a wrong one. */

const ICONS = {
  'Due': 'i-today', 'Coming up': 'i-history', 'Gone quiet': 'i-bell',
  'Due now': 'i-today', 'Start this week': 'i-queue',
  'What moved': 'i-insights', 'What is stuck': 'i-review',
  'Your strategy': 'i-strategy', 'The order of a day': 'i-queue', 'Read next': 'i-playbook',
  'Your answers': 'i-practice', 'Checklist': 'i-check',
  'What the list looks like': 'i-crm', 'Fix these once, before the first outreach': 'i-edit',
  'Ready to send': 'i-check', 'Does your resume say what they ask for': 'i-search',
  'Compare W2 and C2C rates': 'i-columns', 'Tools': 'i-settings', 'Add one by hand': 'i-plus',
  'What it read': 'i-paste',
  'You and your search': 'i-roles', 'The look': 'i-theme', 'Your day': 'i-today',
  'Status dates (F-1)': 'i-status',
  'Tasks finished': 'i-check', 'Contacts logged': 'i-contacts', 'Applied': 'i-jobs',
  'Practised': 'i-practice', 'Your note': 'i-edit',
};

// Buttons, by their words with any trailing "▸" removed. Only actions that
// mean the same thing on every screen; a button not here keeps its text alone.
const BUTTONS = {
  'Done': 'i-check', 'Later': 'i-history', 'Draft': 'i-edit', 'History': 'i-history',
  'Signal': 'i-signal', 'Trace': 'i-history', 'Go to it': 'i-today', 'Roles': 'i-roles',
  'Network': 'i-network', 'Practice': 'i-practice', 'Playbook': 'i-playbook',
  'Recruiters': 'i-contacts', 'Refresh': 'i-search', 'Add': 'i-plus', 'Edit': 'i-edit',
  'Drop': 'i-trash', 'Restore': 'i-history', 'File': 'i-contacts', 'Compare': 'i-columns',
  'Read it': 'i-paste', 'Save this answer': 'i-check', 'Another question': 'i-practice',
  'Track this job': 'i-jobs', 'Start the checked companies': 'i-queue',
  'Build the handbook': 'i-docs', 'Read the handbook': 'i-docs', 'Open Status': 'i-status',
  'Change degree or status': 'i-settings', 'Start this firm': 'i-plus', 'Reopen': 'i-history',
};

const svg = (id, cls) => `<svg class="ic ${cls}" viewBox="0 0 24 24" aria-hidden="true"><use href="#${id}"/></svg>`;

function decorateButtons(root) {
  root.querySelectorAll('button').forEach((b) => {
    if (b.querySelector('svg')) return;          // has an icon of its own already
    const id = BUTTONS[b.textContent.replace(/\s*▸\s*$/, '').trim()];
    if (id) b.insertAdjacentHTML('afterbegin', svg(id, 'bt-ic'));
  });
}

function decorateHeadings(root) {
  root.querySelectorAll('h2, h3').forEach((h) => {
    if (h.querySelector(':scope > svg.hd-ic')) return;
    const id = ICONS[h.textContent.trim()];
    if (!id) return;
    h.insertAdjacentHTML('afterbegin', svg(id, 'hd-ic'));
  });
  decorateButtons(root);
}

/* Once at startup. Views redraw parts of themselves without a screen change
   (the Journal's day, the Settings groups), so new headings are decorated as
   they arrive: one pass per frame, however many nodes changed. */
export function initHeadIcons(root = document.querySelector('main')) {
  decorateHeadings(root);
  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; decorateHeadings(root); });
  }).observe(root, { childList: true, subtree: true });
}
