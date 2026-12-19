/* The signal panel: what has been published about a firm, and the board its own
   careers page names. Hangs off a company row and off a recruiter row, the same
   way the history panel does — not a view of its own.

   Every row is title, publisher, date, link. Nothing is summarised and nothing
   is inferred: a generated "they are hiring aggressively" is a fact you did not
   read, in a message to the people who would know.

   Failure is never silence. "We could not reach it" arrives as a 502 and is
   shown as an error; "we read it and there is nothing" is an empty list that
   says so. */

import { api, esc, setOpen, state, toast } from '../core.js';
import { click } from '../actions.js';

/* The panel belonging to THIS button — Today and Companies can both render the
   same firm, and a bare document lookup opens whichever section sits higher.
   A dialog is a boundary too, and a tighter one: the recruiter record sits
   inside the Recruiters section and holds a Signal panel for the same person
   as the row behind it, so the section alone would find the row's first. */
const panelFor = (b, target) =>
  (b.closest('dialog, section') || document).querySelector(`[data-signal-out="${target}"]`);

/* A person row must show which search found it, because a quoted name still
   returns a different human with the same name. The tool never claims the
   article is about your recruiter — only which query surfaced it. */
const newsRow = (i, person) => `
  <li class="log-item ${i.pinned ? 'pinned' : ''}">
    <span class="log-when">${esc(i.published_at || 'date unknown')}</span>
    <span class="grow">
      <a href="${esc(i.source_url)}" target="_blank" rel="noreferrer">${esc(i.title)}</a>
      <span class="meta">${esc(i.publisher || 'publisher not given')}${person && i.query
        ? ` · found by ${esc(i.query)}` : ''}</span>
    </span>
    <button data-pin="${i.id}" data-person="${person ? 1 : ''}" data-url="${esc(i.source_url)}"
      class="ghost" title="${i.pinned ? 'Pinned — offered with your drafts'
        : person ? 'Opens it first: a quoted name is not proof of identity'
        : 'Pin it to have it offered beside your drafts'}">${i.pinned ? '★' : '☆'}</button>
  </li>`;

const list = (items, person) => (items.length
  ? `<ul class="log">${items.map((i) => newsRow(i, person)).join('')}</ul>`
  : `<p class="empty">Nothing published under that search. That is an answer —
     it is not the same as the lookup failing, which would have said so.</p>`);

/** Company signal: news, and the button that reads their careers page. */
export async function drawSignal(box, cid) {
  const r = await api(`/api/companies/${cid}/news`);
  box.innerHTML = `
    <div class="log-form">
      <span class="meta">${esc(r.query)} · ${r.items.length} item(s)${r.cached
        ? ` · as of ${esc((r.as_of || '').replace('T', ' '))}` : ' · just fetched'}</span>
      <button data-renews="${cid}" class="ghost">Look again</button>
      <button data-findboard="${cid}" class="ghost">Read their careers page</button>
    </div>
    ${list(r.items, false)}`;
}

/* ------------------------------------------------------------------ actions */

click.signal = async (cid, b) => {
  const box = panelFor(b, `company:${cid}`);
  if (!box.hidden) { box.hidden = true; b.textContent = 'Signal ▸'; return; }
  b.textContent = 'Signal …';
  try {
    await drawSignal(box, cid);
    box.hidden = false;
    b.textContent = 'Signal ▾';
  } catch (err) { b.textContent = 'Signal ▸'; throw err; }
};

click.renews = async (cid, b) => {
  const box = b.closest('[data-signal-out]');
  const r = await api(`/api/companies/${cid}/news?refresh=true`);
  toast(`${r.items.length} item(s).`);
  box.innerHTML = '';
  await drawSignal(box, cid);
};

click.findboard = async (cid, b) => {
  b.disabled = true;
  try {
    const r = await api(`/api/companies/${cid}/careers`, { method: 'POST' });
    toast(r.found
      ? `Their site names a ${r.board_type} board: ${r.board_slug}. Open roles will work now.`
      : 'Read their site — it names no Greenhouse, Lever, Ashby or SmartRecruiters '
        + 'board. Recorded as checked, so it is not "nobody looked".');
    // The Open roles column changes either way — "found", or "checked, none".
    // state.redraw() rather than an import of companies.js: the row can be on
    // any view, and importing the view that imports this one is a cycle.
    await state.redraw();
  } finally { b.disabled = false; }
};

click.pin = async (rid, b) => {
  // A person row must be opened before it can be pinned — same two-step as the
  // delete button, for the same reason: the click that matters is the second one.
  if (b.dataset.person && b.dataset.armed !== '1') {
    window.open(b.dataset.url, '_blank', 'noreferrer');
    b.dataset.armed = '1';
    b.textContent = 'pin it?';
    setTimeout(() => { b.dataset.armed = ''; b.textContent = '☆'; }, 8000);
    return;
  }
  const r = await api(`/api/research/${rid}/pin`, {
    method: 'POST', body: JSON.stringify({ pinned: b.textContent.trim() !== '★' }),
  });
  b.dataset.armed = '';
  b.textContent = r.pinned ? '★' : '☆';
  toast(r.pinned ? 'Pinned — it will be offered beside your drafts.' : 'Unpinned.');
};

/** A recruiter: searches you click, plus headlines from one quoted query. */
click.psignal = async (ctid, b) => {
  const box = panelFor(b, `contact:${ctid}`);
  if (!box.hidden) { box.hidden = true; setOpen(b, 'Signal', false); return; }
  try {
    const r = await api(`/api/contacts/${ctid}/signal`);
    box.innerHTML = `
      <div class="log-form">${r.links.map((l) =>
        `<a href="${esc(l.url)}" target="_blank" rel="noreferrer">${esc(l.label)}</a>`).join(' · ')}
      </div>
      <p class="hint">Nothing about a person is fetched or stored beyond the
        headlines below — these are the searches you would type, and you judge
        what comes back.</p>
      ${r.note ? `<p class="empty">${esc(r.note)}</p>` : list(r.items, true)}`;
    box.hidden = false;
    setOpen(b, 'Signal', true);
  } catch (err) { setOpen(b, 'Signal', false); throw err; }
};
