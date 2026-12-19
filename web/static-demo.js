/* The static demo's stand-in for the server. Loaded only by the page that
   scripts/build_static_demo.py writes; the app itself never loads it.

   Owns: answering /api/ requests from the JSON files in /_api/, and refusing
   every change with a message. Does not own the data (built from demo.py) or
   any screen.

   A GET is looked up by path and query, then by path alone; the file name is
   the same rule as `key()` in build_static_demo.py. */
(() => {
  const realFetch = window.fetch.bind(window);
  const key = (path, query) => {
    const q = [...query].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v).replace(/%20/g, '+')}`)
      .join('&');
    return `/_api/${(path + (q ? `?${q}` : '')).replace(/[^A-Za-z0-9_-]/g, '_')}.json`;
  };
  const json = (body, status) => new Response(JSON.stringify(body), {
    status, headers: { 'Content-Type': 'application/json' } });

  window.fetch = async (input, opts = {}) => {
    const url = new URL(typeof input === 'string' ? input : input.url, location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith('/api/')) {
      return realFetch(input, opts);
    }
    const method = (opts.method || 'GET').toUpperCase();
    if (method !== 'GET') {
      return json({ detail: 'This website is for viewing only: nothing is saved. '
        + 'Download the code and run it on your computer to use it.' }, 403);
    }
    const tries = [key(url.pathname, url.searchParams), key(url.pathname, [])];
    // Any day's journal page that was not saved falls back to the build day's.
    if (/^\/api\/journal\/\d{4}-\d{2}-\d{2}$/.test(url.pathname)) tries.push(key('/api/journal/_day', []));
    for (const file of tries) {
      const r = await realFetch(file);
      // A missing file comes back as index.html with a 200 on the host's
      // single-page fallback, so only a JSON answer counts as found.
      if (r.ok && (r.headers.get('content-type') || '').includes('json')) return r;
    }
    return json({ detail: 'Not in the static demo.' }, 404);
  };

  addEventListener('DOMContentLoaded', () => {
    const bar = document.createElement('div');
    bar.className = 'static-demo-bar';
    bar.setAttribute('role', 'status');
    const repo = 'https://github.com/SathishKumarAI/staffing-pipeline-public';
    const link = (href, text) => Object.assign(document.createElement('a'), { href, textContent: text });
    bar.append('For viewing only, with made-up data. Nothing you change is saved. '
      + 'To use it for your own job search, download the code and run it on your computer: ',
      link(repo, 'Get the code'), ' · ', link(`${repo}#run-it`, 'How to run it'));
    document.body.prepend(bar);
  });
})();
