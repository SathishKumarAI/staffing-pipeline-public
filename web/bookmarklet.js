/* Runs inside a LinkedIn profile tab when you click the bookmark.

   It reads the page you are already looking at and posts it to your own machine.
   It does not connect, message, follow, or click anything on your behalf —
   automating those breaks LinkedIn's User Agreement and gets accounts
   restricted. You still press Connect yourself; this only does the filing.

   Selectors are deliberately loose: LinkedIn renames classes constantly, so
   each field falls back to a structural guess and then to whatever the page
   title says, rather than breaking the whole capture. */
(function () {
  var API = 'http://127.0.0.1:__PORT__/api/capture';

  function txt(sel) { return txt_in(document, sel); }

  function txt_in(root, sel) {
    var n = root.querySelector(sel);
    return n ? n.textContent.trim().replace(/\s+/g, ' ') : '';
  }

  /* The person's own URL, never the page's.

     On a profile page those are the same. On a search page or a side panel they
     are not: window.location is the search, identical for everyone listed. That
     string is the contact's identity key on the server, so sending it would
     make every recruiter captured from one search the same person. */
  function profile_url() {
    var here = window.location.href.split('?')[0].split('#')[0];
    if (/\/in\/[^/]+/.test(here)) return here;
    var link = (panel && panel.querySelector('a[href*="/in/"]')) ||
               document.querySelector('main a[href*="/in/"]');
    if (!link) return '';
    return link.href.split('?')[0].split('#')[0];
  }

  // A profile opened in a search side panel has no <h1> and the address bar
  // still shows the *search* URL. Both matter: the panel is where the name is,
  // and the search URL is the same string for every person on the page, so
  // sending it as the profile URL would file the second recruiter on top of
  // the first. Find the panel, then take the name and the /in/ link from it.
  var panel = document.querySelector('aside [href*="/in/"], .entity-result__content, ' +
                                     '[class*="profile-card"], [data-view-name*="profile"]');
  panel = panel ? (panel.closest('aside, li, section, [role="dialog"]') || panel) : null;

  var name = txt('main h1') || txt('h1') ||
             (panel ? txt_in(panel, 'a[href*="/in/"] span[aria-hidden="true"]') ||
                      txt_in(panel, 'a[href*="/in/"]') : '') ||
             (document.title.split('|')[0] || '').replace(/\(\d+\)\s*/, '').trim();

  // the headline sits right under the name; the "top card" wrapper is the only
  // stable-ish landmark, so try it first and fall back to the meta description
  var title = txt('main .text-body-medium') ||
              txt('[class*="top-card"] .text-body-medium') ||
              (document.querySelector('meta[name="description"]') || {}).content || '';

  var location = txt('main .text-body-small.inline') ||
                 txt('[class*="top-card"] .text-body-small:not(.inline)') || '';

  // current company: the experience aside lists it first; the headline's
  // "Recruiter at X" is the fallback everyone's profile actually has
  var company = txt('[aria-label*="Current company"]') ||
                txt('main section[data-view-name*="experience"] span[aria-hidden="true"]') || '';
  if (!company) {
    var m = title.match(/\bat\s+([^|·—-]+)/i);
    company = m ? m[1].trim() : '';
  }

  if (!name) { flash('No profile found on this page — open a person, then click again.', true); return; }

  var url = profile_url();
  if (!url) {
    // Saving with no URL is allowed by the server, but re-clicking the same
    // person would then file them twice with nothing to match on. Say so.
    flash('Found "' + name + '" but not their profile link. Open the full profile ' +
          'for a capture that can be updated later.', true);
  }

  var payload = {
    name: name, title: title.slice(0, 200), company: company.slice(0, 120),
    location: location.slice(0, 120), profile_url: url, source: 'bookmarklet'
  };

  function flash(msg, bad) {
    var d = document.createElement('div');
    d.textContent = msg;
    // The app's own dark surface and its two state colours, written out: this
    // runs on LinkedIn's page, which has none of the app's tokens.
    d.style.cssText = 'position:fixed;z-index:2147483647;right:18px;bottom:18px;max-width:340px;' +
      'padding:12px 16px;border-radius:8px;font:14px/1.45 system-ui,sans-serif;color:#ecebe6;' +
      'background:#232321;border:1px solid ' + (bad ? '#f08a84' : '#62c7a0') +
      ';box-shadow:0 14px 32px rgba(0,0,0,.36)';
    document.body.appendChild(d);
    setTimeout(function () { d.remove(); }, 5000);
  }

  // text/plain keeps this a "simple request": no CORS preflight, which is what
  // usually blocks an https page from talking to a loopback server
  fetch(API, { method: 'POST', mode: 'cors', headers: { 'Content-Type': 'text/plain' },
               body: JSON.stringify(payload) })
    .then(function (r) { return r.json(); })
    .then(function (r) { flash(r.message || 'Saved.'); })
    .catch(function () {
      // last resort: a beacon fires without needing to read the response
      var ok = navigator.sendBeacon &&
        navigator.sendBeacon(API, new Blob([JSON.stringify(payload)], { type: 'text/plain' }));
      flash(ok ? 'Saved (no reply — check the Recruiters tab).'
               : 'Could not reach the pipeline. Start the app, then press this button again.', !ok);
    });
})();
