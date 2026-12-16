// Preloaded through NODE_OPTIONS: adds a structural accessibility audit to every Playwright test.
const fs = require('fs');
const path = require('path');
const Module = require('module');

const read = name => fs.readFileSync(path.join(__dirname, name), 'utf8');
const load = Module._load;
const wrapped = new WeakMap();

function report(found) {
  const perRule = {};
  const unique = [...new Map(found.map(f => [f.rule + f.node, f])).values()]
    .filter(f => (perRule[f.rule] = (perRule[f.rule] || 0) + 1) <= 2).slice(0, 12);
  const lines = unique.map(f => `- [${f.rule}] ${f.help}\n    page: ${f.path}\n    element: ${f.node}`);
  return 'ARC structural accessibility audit failed. The functional steps are judged separately; fix the application '
    + `markup (not the test) so that each item below disappears:\n${lines.join('\n')}`;
}

async function fixture({ page }, use) {
  const found = [];
  let active = false;
  try {
    await page.exposeBinding('__arcAuditReport', (_source, items) => { found.push(...items); });
    await page.addInitScript({ content: `${read('axe.min.js')}\n;${read('probe.js')}` });
    active = true;
  } catch { /* an unusable page must not change the test result */ }
  await use();
  if (!active || page.isClosed()) return;
  try {
    const last = await Promise.race([
      page.evaluate(() => (window.__arcAudit ? window.__arcAudit() : [])),
      new Promise(resolve => setTimeout(() => resolve([]), 3000)),
    ]);
    found.push(...last);
  } catch { /* navigation in progress */ }
  if (found.length) throw new Error(report(found));
}

Module._load = function (...args) {
  const exported = load.apply(this, args);
  if (!exported || typeof exported !== 'object' || typeof exported.defineConfig !== 'function'
      || !exported.test || typeof exported.test.extend !== 'function') return exported;
  if (!wrapped.has(exported)) {
    const test = exported.test.extend({ arcStructureAudit: [fixture, { auto: true, timeout: 15000 }] });
    const copy = { ...exported, test, default: test };
    wrapped.set(exported, copy);
    wrapped.set(copy, copy);
  }
  return wrapped.get(exported);
};
