/* The other ways to reach one person, and the actions on them.

   Moved out of contacts.js on 2026-12-11, unchanged apart from the two fixes
   marked below, because two things now draw this panel: the Edit row on the
   Recruiters table and the recruiter record. It owns the list, the add form
   and the four actions on a point. It does not own the primary email or phone
   shown on the row: those are `contacts` columns, and contacts.js draws them. */

import { api, copyable, esc, state, toast } from '../core.js';
import { change, click } from '../actions.js';

/* The other ways to reach one person.

   A recruiter with exactly one email is not a real recruiter. They move firms,
   they have a work address and a personal one, the desk number dies and the
   mobile does not. The row above holds the *primary* of each kind; everything
   else lives here, each with what it is and whether it still works.

   Nothing is ever deleted on your behalf. An address that bounced is marked
   `bounced` and stays — delete it and you will find it again in six weeks,
   somewhere else, and try it again. */
const KINDS = [['email', 'Email'], ['phone', 'Phone'], ['linkedin', 'LinkedIn'],
  ['booking', 'Booking link'], ['other', 'Other']];

const STATUS_NOTE = {
  current: 'works, as far as you know',
  old: 'theirs once — kept so you do not rediscover it',
  bounced: 'tried, and it failed',
};

export async function drawPoints(pid, box) {
  const pts = await api(`/api/contacts/${pid}/points`);
  box.innerHTML = `
    <h4 class="points-head">Also reachable at
      <span class="meta">${pts.length || 'nothing else on file'}</span></h4>
    ${pts.length ? `<ul class="point-list">${pts.map((p) => `
      <li class="point ${esc(p.status)}">
        <span class="point-kind">${esc(p.kind)}</span>
        <span class="point-val">${p.kind === 'email' || p.kind === 'phone'
          ? copyable(p.value) : esc(p.value)}</span>
        ${p.label ? `<span class="point-label">${esc(p.label)}</span>` : ''}
        <span class="point-status" title="${esc(STATUS_NOTE[p.status] || '')}"
          >${esc(p.status)}</span>
        <span class="point-acts">
          <select data-ptstatus="${pid}:${p.id}" aria-label="Status">
            ${['current', 'old', 'bounced'].map((sv) => `<option value="${sv}"
              ${sv === p.status ? 'selected' : ''}>${sv}</option>`).join('')}
          </select>
          ${['email', 'phone', 'linkedin', 'booking'].includes(p.kind)
            ? `<button data-ptprimary="${pid}:${p.id}" class="icon-btn"
                 title="Make this the primary ${esc(p.kind)}"
                 aria-label="Make primary"
                 ><svg class="ic" viewBox="0 0 24 24"><use href="#i-check"/></svg></button>`
            : ''}
          <button data-ptdrop="${pid}:${p.id}" class="icon-btn danger"
            title="Remove" aria-label="Remove"
            ><svg class="ic" viewBox="0 0 24 24"><use href="#i-trash"/></svg></button>
        </span>
      </li>`).join('')}</ul>` : ''}
    <div class="log-form point-add">
      <select data-pt="kind" aria-label="Kind">
        ${KINDS.map(([k, label]) => `<option value="${k}">${label}</option>`).join('')}
      </select>
      <input data-pt="value" placeholder="Address, number or link" size="26">
      <input data-pt="label" placeholder="work, personal, old firm…" size="16">
      <select data-pt="status" aria-label="Status">
        <option value="current">current</option>
        <option value="old">old</option>
        <option value="bounced">bounced</option>
      </select>
      <button data-ptadd="${pid}">Add</button>
    </div>`;
}

/* Both ids travel in one attribute — the contact's and the point's — because a
   point is only ever addressed through its owner, and the route says so too. */
const pair = (v) => v.split(':').map(Number);

click.ptadd = async (pid, b) => {
  const wrap = b.closest('.point-add');
  const val = (f) => wrap.querySelector(`[data-pt="${f}"]`).value.trim();
  if (!val('value')) return toast('Nothing to add.', true);
  try {
    await api(`/api/contacts/${pid}/points`, {
      method: 'POST',
      body: JSON.stringify({ kind: val('kind'), value: val('value'),
        label: val('label'), status: val('status') }),
    });
  } catch (e) {
    return toast(String(e.message || e), true);
  }
  await drawPoints(pid, b.closest('[data-points]')
    || document.querySelector(`[data-points="${pid}"]`));
};

/* A change handler is handed the ELEMENT, not the attribute's value: that is
   how main.js calls every `change.*`. This one was written like a click
   handler, `(v, sel)`, so `v` was the <select>, `pair(v)` threw "v.split is
   not a function", and marking an address old or bounced only ever produced
   an error toast. */
change.ptstatus = async (sel) => {
  const [pid, id] = pair(sel.dataset.ptstatus);
  await api(`/api/contacts/${pid}/points/${id}`, {
    method: 'PATCH', body: JSON.stringify({ status: sel.value }),
  });
  await drawPoints(pid, sel.closest('[data-points]'));
};

click.ptprimary = async (v, b) => {
  const [pid, id] = pair(v);
  const r = await api(`/api/contacts/${pid}/points/${id}/primary`, { method: 'POST' });
  toast(r.kept_as_old
    ? `Primary ${r.kind} is now ${r.primary}. ${r.kept_as_old} kept as old.`
    : `Primary ${r.kind} is now ${r.primary}.`);
  /* The table or the record, whichever this button is in. Both can hold a
     panel for the same person, and after the redraw a bare document lookup
     finds the table's hidden one first. state.redraw() and not an import of
     contacts.js: that file imports this one. */
  const where = b.closest('dialog, section');
  await state.redraw();
  const box = where?.querySelector(`[data-points="${pid}"]`);
  if (box) await drawPoints(pid, box);
};

click.ptdrop = async (v, b) => {
  const [pid, id] = pair(v);
  if (b.dataset.armed !== '1') {
    b.dataset.armed = '1';
    b.classList.add('armed');
    b.title = 'Click again to remove. Marking it old or bounced keeps it instead.';
    setTimeout(() => { b.dataset.armed = ''; b.classList.remove('armed'); }, 4000);
    return;
  }
  await api(`/api/contacts/${pid}/points/${id}`, { method: 'DELETE' });
  await drawPoints(pid, b.closest('[data-points]'));
};
