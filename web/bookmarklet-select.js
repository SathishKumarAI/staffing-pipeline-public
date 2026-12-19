/* "Read what I highlighted". Runs on whatever page you press it on.

   It takes the text you selected with the mouse, and nothing else on the page,
   and opens this app's Paste screen with that text in the box. From there it is
   exactly as if you had copied and pasted it: the parser reads it, shows every
   field beside the line it came from, and nothing is saved until you press File.

   It makes NO request. It opens a tab on your own machine, and the text rides
   in the part of the address after the #, which a browser never sends to a
   server. So there is no cross-origin call here for the app to allow, and
   /api/capture stays the one route another site can reach. */
(function () {
  var APP = 'http://127.0.0.1:__PORT__/paste';
  var MAX = 6000;      // a signature or a job post; not a whole inbox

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
  if (!text) {
    flash('Highlight some text first: drag the mouse over a signature or a job post, ' +
          'then press this button again.', true);
    return;
  }
  var cut = text.length > MAX;
  var w = window.open(APP + '#text=' + encodeURIComponent(text.slice(0, MAX)), '_blank');
  if (!w) {
    flash('The browser blocked the new tab. Allow pop-ups for this site once, then press again.', true);
    return;
  }
  flash(cut ? 'Opened in the pipeline. Only the first ' + MAX + ' characters were sent.'
            : 'Opened in the pipeline. Nothing is saved until you press File there.');
})();
