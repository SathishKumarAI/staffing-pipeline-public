/* "Save this job". Runs on whatever page you press it on.

   It takes the title of the job page you have open, the page's address, the
   site's own name for itself when the page states one, and the text you
   highlighted, and opens this app's Applications screen with those in the
   form. Nothing is saved until you press Track this job there.

   With nothing highlighted it carries no description: it does not take the
   whole page. The page's text is a company's words, a menu and a footer, and
   only you know which part is the job.

   It makes NO request. It opens a tab on your own machine, and what it read
   rides in the part of the address after the #, which a browser never sends
   to a server. It presses nothing on the page it runs on. */
(function () {
  var APP = 'http://127.0.0.1:__PORT__/jobs';
  var MAX = 6000;      // one job description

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

  var text = String(window.getSelection ? window.getSelection() : '').trim();
  var h1 = ((document.querySelector('main h1') || document.querySelector('h1') || {}).textContent || '');
  // "Senior ML Engineer | Acme" and "Senior ML Engineer - Acme Careers" both
  // start with the title.
  var fromTitle = (document.title || '').replace(/^\(\d+\)\s*/, '').split(/\s[|\-–—:·]\s/)[0];
  var title = (h1 || fromTitle).replace(/\s+/g, ' ').trim().slice(0, 160);
  // The site's name for itself, when it states one. A field to check, not a fact.
  var site = document.querySelector('meta[property="og:site_name"]');
  var firm = ((site && site.getAttribute('content')) || '').replace(/\s+/g, ' ').trim().slice(0, 80);

  if (!title) {
    flash('Could not find a job title on this page. Open the job itself, then press again.', true);
    return;
  }
  var q = 'title=' + encodeURIComponent(title) + '&url=' + encodeURIComponent(window.location.href) +
    '&firm=' + encodeURIComponent(firm) + '&text=' + encodeURIComponent(text.slice(0, MAX));
  var w = window.open(APP + '#' + q, '_blank');
  if (!w) {
    flash('The browser blocked the new tab. Allow pop-ups for this site once, then press again.', true);
    return;
  }
  flash(text ? 'Opened in the pipeline with the text you highlighted. Nothing is saved until you press Track this job.'
             : 'Opened in the pipeline. To carry the description too, highlight it first and press again.');
})();
