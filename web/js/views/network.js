/* Network: the people you are building connections with, and when to write again.

   Owns: the add form, the list, and changing a row (what you learned, the next
   follow-up, done). Does not own the checks (routes/connections.py) or the
   follow-up block in Your day (dayplan.py). Finds its elements inside
   #view-network, never the whole page: two views can hold the same ids. */

import { api, el, esc, toast } from '../core.js';
import { change, click } from '../actions.js';

const sec = () => el('#view-network');

/* Redesign 08 (2026-12-19): a table row a person, with what you learned on a
   line of its own under them; the follow-up date red once it has passed. */
function row(c, how, today) {
  const late = c.next_on && c.next_on <= today && !c.done;
  return `<tr class="${c.done ? 'done-row' : ''}">
    <th scope="row">${c.profile_url ? `<a href="${esc(c.profile_url)}" target="_blank"
      rel="noreferrer">${esc(c.name)}</a>` : esc(c.name)}</th>
    <td><span class="badge how">${esc(how[c.how] || c.how)}</span></td>
    <td>${esc(c.company)}</td>
    <td class="num">${esc(c.met_on)}</td>
    <td><input type="date" class="${late ? 'late' : ''}" data-netnext="${c.id}" value="${esc(c.next_on)}"
      aria-label="Next follow-up with ${esc(c.name)}"></td>
    <td class="row-actions"><details class="row-menu"><summary aria-label="More for ${esc(c.name)}">⋯</summary>
      <div class="menu"><button data-netdone="${c.id}:${c.done ? 0 : 1}">${c.done ? 'Reopen' : 'Mark done'}</button></div></details></td>
  </tr>
  <tr class="learned-row"><td colspan="6"><textarea rows="1" data-netlearned="${c.id}"
    placeholder="What you learned, what they suggested" aria-label="What you learned from ${esc(c.name)}">${esc(c.learned)}</textarea></td></tr>`;
}

export async function drawNetwork() {
  const r = await api('/api/connections');
  const s = sec();
  s.querySelector('#net-how').innerHTML = Object.entries(r.how)
    .map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join('');
  s.querySelector('#net-head').innerHTML = `<div class="insight-stats net-stats">
    <div class="stat-card"><span>Open connections</span><b>${r.open}</b><small>not marked done</small></div>
    <div class="stat-card ${r.due ? 'is-red' : ''}"><span>Follow-ups due</span><b>${r.due}</b>
      <small>they are in Your day on Today</small></div></div>`;
  s.querySelector('#net-list').innerHTML = r.connections.length
    ? `<div class="scroll"><table class="net-table"><thead><tr><th>Name</th><th>How you know them</th>
      <th>Works at</th><th>Met</th><th>Next follow-up</th><th class="row-actions"></th></tr></thead>
      <tbody>${r.connections.map((c) => row(c, r.how, r.today)).join('')}</tbody></table></div>`
    : `<div class="me-card net-empty"><h3>Start with an alumnus of your school.</h3>
      <p class="meta">People who are not recruiters: alumni, ex-colleagues, referrals. Write down what
        you learned and when to write again.</p>
      <p><button class="btn-primary" data-netopen="1">Add a connection</button>
        <button class="btn-secondary" data-goview="playbook">Open the message to send</button></p></div>`;
}

click.netopen = () => sec().querySelector('#net-dialog').showModal();
click.netclose = () => sec().querySelector('#net-dialog').close();

click.netadd = async () => {
  const s = sec();
  const v = (id) => s.querySelector(id).value;
  await api('/api/connections', {
    method: 'POST',
    body: JSON.stringify({ name: v('#net-name'), how: v('#net-how'), company: v('#net-company'),
      profile_url: v('#net-url'), met_on: v('#net-met'), next_on: v('#net-next') }),
  });
  ['#net-name', '#net-company', '#net-url', '#net-met', '#net-next'].forEach((id) => {
    s.querySelector(id).value = '';
  });
  sec().querySelector('#net-dialog').close();
  toast('Added.');
  await drawNetwork();
};

click.netdone = async (v) => {
  const [id, on] = v.split(':');
  await api(`/api/connections/${id}`, { method: 'PATCH', body: JSON.stringify({ done: on === '1' }) });
  await drawNetwork();
};

change.netlearned = async (box) => {
  await api(`/api/connections/${box.dataset.netlearned}`, {
    method: 'PATCH', body: JSON.stringify({ learned: box.value }),
  });
  toast('Saved.');
};

change.netnext = async (input) => {
  await api(`/api/connections/${input.dataset.netnext}`, {
    method: 'PATCH', body: JSON.stringify({ next_on: input.value }),
  });
  await drawNetwork();
};
