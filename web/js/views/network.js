/* Network: the people you are building connections with, and when to write again.

   Owns: the add form, the list, and changing a row (what you learned, the next
   follow-up, done). Does not own the checks (routes/connections.py) or the
   follow-up block in Your day (dayplan.py). Finds its elements inside
   #view-network, never the whole page: two views can hold the same ids. */

import { api, el, esc, toast } from '../core.js';
import { change, click } from '../actions.js';

const sec = () => el('#view-network');

function row(c, how, today) {
  const late = c.next_on && c.next_on <= today && !c.done;
  return `<li class="log-item${c.done ? ' system' : ''}">
    <span class="grow"><b>${c.profile_url ? `<a href="${esc(c.profile_url)}" target="_blank"
      rel="noreferrer">${esc(c.name)}</a>` : esc(c.name)}</b>
      <span class="meta">${esc(how[c.how] || c.how)}${c.company ? `, ${esc(c.company)}` : ''}${
    c.met_on ? `, met ${esc(c.met_on)}` : ''}</span>
      <textarea rows="2" data-netlearned="${c.id}" placeholder="What you learned, what they suggested"
        aria-label="What you learned from ${esc(c.name)}">${esc(c.learned)}</textarea></span>
    <label class="meta${late ? ' warn' : ''}">Next
      <input type="date" data-netnext="${c.id}" value="${esc(c.next_on)}"></label>
    <button class="ghost" data-netdone="${c.id}:${c.done ? 0 : 1}">${c.done ? 'Reopen' : 'Done'}</button>
  </li>`;
}

export async function drawNetwork() {
  const r = await api('/api/connections');
  const s = sec();
  s.querySelector('#net-how').innerHTML = Object.entries(r.how)
    .map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join('');
  s.querySelector('#net-head').innerHTML = `
    <div class="stats"><div class="stat"><b>${r.open}</b><span>open ${r.open === 1 ? 'connection' : 'connections'}</span></div>
    <div class="stat ${r.due ? 'warn' : 'zero'}"><b>${r.due}</b><span>${r.due === 1 ? 'follow-up' : 'follow-ups'} due</span>
      <small>they are in Your day on Today</small></div></div>`;
  s.querySelector('#net-list').innerHTML = r.connections.length
    ? `<ul class="log">${r.connections.map((c) => row(c, r.how, r.today)).join('')}</ul>`
    : '<p class="empty">No one yet. Start with an alumnus of your school: the Playbook section "Make connections" has a message to send.</p>';
}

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
