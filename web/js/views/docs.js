/* Docs: every doc in the repo, read on this machine, and the handbook.

   Owns: the list on the left, the reader on the right, the two handbook
   buttons, and which doc was open last (kept in this browser). Does not own
   which docs exist or their HTML: the server lists them (handbook.py) and
   renders them (mdhtml.py), escaped before any markup is added, which is why
   the reader may take its HTML as it comes. A link to another .md opens it
   here; a diagram is shown as its source. */

import { api, el, esc, toast } from '../core.js';
import { click } from '../actions.js';

const OPEN_KEY = 'staffing.docOpen';
const stored = () => { try { return localStorage.getItem(OPEN_KEY) || ''; } catch { return ''; } };
const store = (v) => { try { localStorage.setItem(OPEN_KEY, v); } catch { /* private mode */ } };

/* Redesign 19 (2026-12-19): Start here stays open; every other group sits
   under "For developers", folded. The search narrows the list by title. */
const FOR_USERS = ['Start here'];

function list(r, open) {
  const q = (el('#docs-q')?.value || '').trim().toLowerCase();
  const docs = r.docs.filter((d) => !q || d.title.toLowerCase().includes(q) || d.path.toLowerCase().includes(q));
  const button = (d) => `<button class="ghost${d.path === open ? ' on' : ''}" data-doc="${esc(d.path)}"
      title="${esc(d.path)}">${esc(d.title)}</button>`;
  const groups = [...new Set(docs.map((d) => d.group))];
  const block = (g) => `<p class="docs-group">${esc(g)}</p>${docs.filter((d) => d.group === g).map(button).join('')}`;
  const dev = groups.filter((g) => !FOR_USERS.includes(g));
  return `${r.handbook.built ? `<button class="ghost${open === ':handbook' ? ' on' : ''}" data-doc=":handbook"
        title="${esc(r.handbook.path)}">Read the handbook</button>` : ''}
    ${groups.filter((g) => FOR_USERS.includes(g)).map(block).join('')}
    ${dev.length ? `<details class="docs-dev"${q || dev.includes(r.docs.find((d) => d.path === open)?.group) ? ' open' : ''}>
      <summary>For developers</summary>${dev.map(block).join('')}</details>` : ''}
    ${docs.length ? '' : '<p class="empty">No doc has that in its title.</p>'}`;
}

/* A long doc gets an outline at the right: its headings, each a jump. */
function outline(body) {
  const heads = [...body.querySelectorAll('h2, h3')];
  heads.forEach((h, n) => { h.id = h.id || `doc-h-${n}`; });
  el('#doc-outline').innerHTML = heads.length >= 4 ? `<p class="docs-group">On this page</p>${heads.map((h) =>
    `<button class="ghost ${h.tagName === 'H3' ? 'sub' : ''}" data-docjump="${h.id}">${esc(h.textContent)}</button>`).join('')}` : '';
}

async function show(path) {
  const body = el('#doc-body');
  const d = path === ':handbook' ? await api('/api/library/handbook')
    : await api(`/api/library/read?path=${encodeURIComponent(path)}`);
  body.innerHTML = `<p class="meta">${esc(d.path)}</p>${d.html}`;
  outline(body);
  body.scrollTop = 0;
  body.focus({ preventScroll: true });
  store(path);
  document.querySelectorAll('#docs-list [data-doc]').forEach((b) => {
    b.classList.toggle('on', b.dataset.doc === path);
  });
}

let last = null;          // the list, kept so the search narrows it without a fetch

export async function drawDocs() {
  const r = await api('/api/library');
  last = r;
  el('#docs-built').textContent = r.handbook.built ? `Handbook built ${r.handbook.built}` : '';
  const want = stored();
  const open = want === ':handbook' && r.handbook.built ? want
    : r.docs.some((d) => d.path === want) ? want : (r.docs[0]?.path || '');
  el('#docs-list').innerHTML = list(r, open);
  if (open) await show(open);
  else el('#doc-body').innerHTML = '<p class="empty">No docs found beside this app.</p>';
}

/* Also a link inside a doc to another doc: mdhtml.py makes it a button. */
click.doc = (path) => show(path);
click.docjump = (id) => document.getElementById(id)?.scrollIntoView({ block: 'start', behavior: 'smooth' });
el('#docs-q').addEventListener('input', () => {
  if (last) el('#docs-list').innerHTML = list(last, stored());
});

click.buildhandbook = async (_, b) => {
  b.disabled = true;
  try {
    const h = await api('/api/library/handbook', { method: 'POST' });
    toast(`Handbook built from ${h.docs} docs, ${Math.round(h.bytes / 1024)} KB, at ${h.path}.`);
    store(':handbook');
    await drawDocs();
  } finally { b.disabled = false; }
};
