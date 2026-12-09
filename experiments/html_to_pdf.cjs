// Print an HTML file to PDF with Playwright's Chromium.
// Usage: NODE_PATH=<arc-bench-lite>/node_modules node html_to_pdf.cjs <in.html> <out.pdf>
const path = require('node:path');
const { chromium } = require('playwright');
(async () => {
  const [input, output] = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto('file://' + path.resolve(input), { waitUntil: 'load' });
  await page.pdf({ path: output, format: 'A4', printBackground: true, preferCSSPageSize: true });
  await browser.close();
  console.log(output);
})();
