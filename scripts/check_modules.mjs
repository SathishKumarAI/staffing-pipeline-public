/* Every import in web/js resolves, and every name imported is actually exported.
 *
 *     node scripts/check_modules.mjs
 *
 * There is no build step, so nothing else would catch a renamed export until the
 * browser silently loaded a module whose binding is undefined. It parses rather
 * than runs: these modules touch the DOM at import time, and a fake DOM built to
 * satisfy them would test the fake.
 *
 * What it cannot tell you: whether a handler fires when you click. That needs a
 * browser and a hand.
 */

import { readFileSync, readdirSync, statSync } from 'node:fs';
import { dirname, resolve, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'web', 'js');

const walk = (dir) => readdirSync(dir).flatMap((f) => {
  const p = resolve(dir, f);
  return statSync(p).isDirectory() ? walk(p) : p.endsWith('.js') ? [p] : [];
});

const exportsOf = (src) => {
  const names = new Set();
  for (const m of src.matchAll(/^export\s+(?:async\s+)?(?:function|const|let|class)\s+([A-Za-z_$][\w$]*)/gm)) {
    names.add(m[1]);
  }
  // `export const a = 1, b = 2` and `export { a, b }`
  for (const m of src.matchAll(/^export\s*\{([^}]*)\}/gm)) {
    m[1].split(',').forEach((n) => n.trim() && names.add(n.trim().split(/\s+as\s+/).pop()));
  }
  return names;
};

const files = walk(ROOT);
const cache = new Map(files.map((f) => [f, readFileSync(f, 'utf8')]));
const problems = [];

for (const [file, src] of cache) {
  const here = relative(ROOT, file).replace(/\\/g, '/');
  for (const m of src.matchAll(/^import\s+(?:([\s\S]*?)\s+from\s+)?['"]([^'"]+)['"]/gm)) {
    const [, clause, spec] = m;
    const target = resolve(dirname(file), spec);
    if (!cache.has(target)) { problems.push(`${here}: imports ${spec}, which is not a file`); continue; }
    if (!clause) continue;                                   // side-effect import
    const named = clause.match(/\{([^}]*)\}/);
    if (!named) continue;                                    // default import; none here
    const available = exportsOf(cache.get(target));
    for (const raw of named[1].split(',')) {
      const name = raw.trim().split(/\s+as\s+/)[0];
      if (name && !available.has(name)) {
        problems.push(`${here}: imports { ${name} } from ${spec}, which does not export it`);
      }
    }
  }
}

console.log(`${files.length} modules, ${problems.length} problems`);
problems.forEach((p) => console.log('  ' + p));
process.exit(problems.length ? 1 : 0);
