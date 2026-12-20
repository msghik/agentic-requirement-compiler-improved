// Print an HTML file to PDF with Playwright's Chromium, with a page-number footer.
// Usage: NODE_PATH=<arc-bench-lite>/node_modules node html_to_pdf.cjs <in.html> <out.pdf>
const path = require('node:path');
const { chromium } = require('playwright');

const footer = `
<div style="width:100%; padding:0 15mm; font-family:Inter, 'DejaVu Sans', sans-serif; font-size:7.5pt;
            color:#4A5568; display:flex; justify-content:space-between;">
  <span>Closing the requirement-to-test semantic gap in ARC</span>
  <span><span style="color:#C8611A; font-weight:600;" class="pageNumber"></span> / <span class="totalPages"></span></span>
</div>`;

(async () => {
  const [input, output] = process.argv.slice(2);
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto('file://' + path.resolve(input), { waitUntil: 'networkidle' });
  await page.evaluate(() => document.fonts.ready);
  await page.pdf({
    path: output, format: 'A4', printBackground: true, preferCSSPageSize: true,
    displayHeaderFooter: true, headerTemplate: '<span></span>', footerTemplate: footer,
  });
  await browser.close();
  console.log(output);
})();
