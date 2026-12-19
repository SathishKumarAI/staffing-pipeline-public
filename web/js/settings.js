/* Your settings, the same on every screen.

   Owns: loading them once at startup into `state.settings` (values) and
   `state.choices` (the labels the Settings page shows), saving a change, and
   applying the two that change the look: theme and motion. Does not own the
   defaults or what is allowed (src/staffing/settings.py, the one defaults
   file) or the page that shows them (views/settingspage.js).

   They live in the database, not in this browser, so a choice made once holds
   on every screen and survives a cleared browser. The theme starts light. */

import { api, state } from './core.js';

export function applyLook() {
  const root = document.documentElement;
  const s = state.settings || {};
  // "system" sets nothing, so the stylesheet's media query decides.
  if (s.theme === 'light' || s.theme === 'dark') root.setAttribute('data-theme', s.theme);
  else root.removeAttribute('data-theme');
  root.dataset.motion = s.motion === 'off' ? 'off' : 'on';
  root.dataset.density = s.density === 'compact' ? 'compact' : 'comfortable';
}

export async function loadSettings() {
  const r = await api('/api/settings');
  state.settings = r.values;
  state.choices = r.choices;
  applyLook();
  return r;
}

/* Only the keys you pass change. The server checks each one and refuses the
   whole request on a bad value, so a failed save leaves every setting as it was. */
export async function saveSettings(changes) {
  const r = await api('/api/settings', { method: 'PUT', body: JSON.stringify(changes) });
  state.settings = r.values;
  applyLook();
  return r.values;
}
