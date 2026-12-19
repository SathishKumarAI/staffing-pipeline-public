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

function list(r, open) {
  let group = '';
  const rows = r.docs.map((d) => {
    const head = d.group !== group ? `<p class="docs-group">${esc((group = d.group))}</p>` : '';
    return `${head}<button class="ghost${d.path === open ? ' on' : ''}" data-doc="${esc(d.path)}"
      title="${esc(d.path)}">${esc(d.title)}</button>`;
  }).join('');
  return `<div class="docs-hand">
      <button class="primary" data-buildhandbook="1"
        title="Writes every doc below into one file beside your database">Build the handbook</button>
      ${r.handbook.built ? `<button class="ghost${open === ':handbook' ? ' on' : ''}" data-doc=":handbook"
        title="${esc(r.handbook.path)}">Read the handbook</button>
        <span class="meta">Built ${esc(r.handbook.built)}</span>` : ''}
    </div>${rows}`;
}

async function show(path) {
  const body = el('#doc-body');
  const d = path === ':handbook' ? await api('/api/library/handbook')
    : await api(`/api/library/read?path=${encodeURIComponent(path)}`);
  body.innerHTML = `<p class="meta">${esc(d.path)}</p>${d.html}`;
  body.scrollTop = 0;
  body.focus({ preventScroll: true });
  store(path);
  document.querySelectorAll('#docs-list [data-doc]').forEach((b) => {
    b.classList.toggle('on', b.dataset.doc === path);
  });
}

export async function drawDocs() {
  const r = await api('/api/library');
  const want = stored();
  const open = want === ':handbook' && r.handbook.built ? want
    : r.docs.some((d) => d.path === want) ? want : (r.docs[0]?.path || '');
  el('#docs-list').innerHTML = list(r, open);
  if (open) await show(open);
  else el('#doc-body').innerHTML = '<p class="empty">No docs found beside this app.</p>';
}

/* Also a link inside a doc to another doc: mdhtml.py makes it a button. */
click.doc = (path) => show(path);

click.buildhandbook = async (_, b) => {
  b.disabled = true;
  try {
    const h = await api('/api/library/handbook', { method: 'POST' });
    toast(`Handbook built from ${h.docs} docs, ${Math.round(h.bytes / 1024)} KB, at ${h.path}.`);
    store(':handbook');
    await drawDocs();
  } finally { b.disabled = false; }
};
