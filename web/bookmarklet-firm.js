/* "Find this firm". Runs on whatever page you press it on.

   It works out the name of the company whose page you are on and opens this
   app's Companies screen searched for that name, so you can see at once
   whether the firm is on your list and where it stands.

   The name comes from, in order: text you highlighted, the heading of a
   LinkedIn company page, or the first part of the page's title. It is a search
   term and nothing more. It is never turned into a job-board address or a
   guess at one.

   It makes NO request. It opens a tab on your own machine, with the name after
   the # in the address, which a browser never sends to a server. */
(function () {
  var APP = 'http://127.0.0.1:__PORT__/companies';

  function flash(msg, bad) {
    var d = document.createElement('div');
    d.textContent = msg;
    d.style.cssText = 'position:fixed;z-index:2147483647;right:18px;bottom:18px;max-width:340px;' +
      'padding:12px 16px;border-radius:8px;font:14px/1.45 system-ui,sans-serif;color:#ecebe6;' +
      'background:#232321;border:1px solid ' + (bad ? '#f08a84' : '#62c7a0') +
      ';box-shadow:0 14px 32px rgba(0,0,0,.36)';
    document.body.appendChild(d);
    setTimeout(function () { d.remove(); }, 5000);
  }

  var picked = String(window.getSelection ? window.getSelection() : '').trim();
  var heading = /linkedin\.com\/company\//.test(window.location.href)
    ? ((document.querySelector('main h1') || document.querySelector('h1') || {}).textContent || '')
    : '';
  // "Acme Staffing | Careers" and "Acme Staffing - Home" both mean Acme Staffing.
  var fromTitle = (document.title || '').replace(/^\(\d+\)\s*/, '').split(/\s[|\-–—:·]\s/)[0];
  var name = (picked || heading || fromTitle).replace(/\s+/g, ' ').trim().slice(0, 80);

  if (!name) {
    flash('Could not tell which company this page is about. Highlight its name, ' +
          'then press this button again.', true);
    return;
  }
  var w = window.open(APP + '#q=' + encodeURIComponent(name), '_blank');
  if (!w) {
    flash('The browser blocked the new tab. Allow pop-ups for this site once, then press again.', true);
    return;
  }
  flash('Looking for "' + name + '" in your list.');
})();
