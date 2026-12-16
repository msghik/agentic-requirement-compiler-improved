// Runs inside the page: structural accessibility audit (axe-core rules + two containment rules).
(() => {
  if (window.__arcAudit || window !== window.top) return;
  const RULES = ['nested-interactive', 'button-name', 'link-name', 'label', 'select-name', 'input-button-name',
    'aria-input-field-name', 'aria-toggle-field-name', 'aria-dialog-name', 'aria-required-attr',
    'aria-required-children', 'aria-required-parent', 'aria-valid-attr', 'aria-valid-attr-value',
    'aria-hidden-focus', 'list', 'listitem', 'landmark-unique', 'landmark-no-duplicate-main',
    'page-has-heading-one', 'empty-heading'];
  const CONTAINERS = new Set(['region', 'navigation', 'dialog', 'alertdialog', 'form', 'group', 'search',
    'complementary', 'main', 'list']);
  const RECORD = 'article, li, tr, [role="article"], [role="listitem"], [role="row"]';
  const CONTROL = 'a[href], button, input, select, textarea, [role="button"], [role="link"], [role="checkbox"], [role="menuitem"]';
  const shown = el => el.getClientRects().length > 0 && !el.closest('[aria-hidden="true"]');
  const brief = el => el.cloneNode(false).outerHTML.replace(/\s(style|class)="[^"]*"/g, '').slice(0, 160);

  function containment() {
    const found = [];
    const { text, aria } = axe.commons;
    for (const el of document.querySelectorAll('section, nav, aside, main, form, fieldset, dialog, ul, ol, [role]')) {
      const role = aria.getRole(el);
      if (!shown(el) || !CONTAINERS.has(role)) continue;
      const name = text.accessibleText(el).trim();
      if (!name) continue;
      for (let up = el.parentElement; up; up = up.parentElement) {
        if (CONTAINERS.has(aria.getRole(up)) && text.accessibleText(up).trim() === name) {
          found.push({ rule: 'same-name-nesting', help: `"${name}" is declared by two nested containers; `
            + 'keep one element with that role and name and remove the role/label from the other', node: brief(up) + ' > ' + brief(el) });
          break;
        }
      }
    }
    for (const el of document.querySelectorAll(CONTROL)) {
      const up = el.parentElement && el.parentElement.closest('a[href], button, [role="button"], [role="link"]');
      if (up && shown(el)) {
        found.push({ rule: 'control-in-control', help: 'an interactive element is nested inside another link or button; '
          + 'keep one of them', node: brief(up) + ' > ' + brief(el) });
      }
    }
    for (const outer of document.querySelectorAll(RECORD)) {
      if (!shown(outer)) continue;
      const inner = [...outer.querySelectorAll(RECORD)].filter(el => shown(el) && el.parentElement.closest(RECORD) === outer);
      if (inner.length !== 1 || inner[0].parentElement.closest('ul, ol, table') !== outer.closest('ul, ol, table')) continue;
      const outside = [...outer.querySelectorAll(CONTROL)].filter(el => shown(el) && !inner[0].contains(el));
      if (outside.length) {
        found.push({ rule: 'split-record', help: 'one record is split over two nested record elements, so its controls are outside '
          + 'the element that holds its text; use a single li/article/tr that contains both', node: brief(outer) + ' > ' + brief(inner[0]) });
      }
    }
    return found;
  }

  let queue = Promise.resolve();
  const audit = () => (queue = queue.then(async () => {
    if (!document.body || !document.body.querySelector('button, a, input, main, h1')) return [];
    const modal = [...document.querySelectorAll('dialog[open], [role="dialog"], [role="alertdialog"], [aria-modal="true"]')].some(shown);
    const values = RULES.filter(rule => !(modal && rule === 'page-has-heading-one'));
    const result = await axe.run(document, { runOnly: { type: 'rule', values }, resultTypes: ['violations'] });
    const found = result.violations.flatMap(v => v.nodes.slice(0, 3).map(n => ({ rule: v.id, help: v.help, node: n.html.slice(0, 220) })));
    axe.setup(document);
    try { found.push(...containment()); } finally { axe.teardown(); }
    return found.map(item => ({ ...item, path: location.pathname }));
  }).catch(() => []));
  window.__arcAudit = audit;

  const later = window.setTimeout.bind(window), cancel = window.clearTimeout.bind(window);
  let timer;
  const schedule = () => {
    cancel(timer);
    timer = later(async () => {
      const found = await audit();
      if (found.length && window.__arcAuditReport) window.__arcAuditReport(found);
    }, 300);
  };
  const start = () => {
    new MutationObserver(schedule).observe(document.documentElement, { childList: true, subtree: true, attributes: true });
    schedule();
  };
  if (document.documentElement) start(); else document.addEventListener('DOMContentLoaded', start);
})();
