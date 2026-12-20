#!/usr/bin/env python3
"""Render the Markdown report to styled, print-ready HTML (then: node html_to_pdf.cjs in.html out.pdf).

Usage: md_to_html.py <in.md> <out.html>      requires: pip install markdown

Layout: everything before the first "## " heading becomes the title band; the "Summary" section becomes a
tinted card; numbered "## N. Title" headings get a coloured number. Palette matches the slide deck.
"""
import re
import sys
from pathlib import Path

import markdown

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&family=JetBrains+Mono:wght@400;600&display=swap');
:root { --ink:#172A3A; --paper:#FFFFFF; --tint:#EEF3F6; --soft:#4A5568; --base:#2F6F9F; --accent:#C8611A;
        --rule:#D5DEE5; --onDark:#D6E3EA; }
@page { size: A4; margin: 16mm 0 18mm; }
@page :first { margin-top: 0; }
* { box-sizing: border-box; }
body { font-family: Inter, "DejaVu Sans", sans-serif; font-size: 9.6pt; line-height: 1.5; color: var(--ink);
       margin: 0; padding: 0 15mm; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
p { margin: 0 0 6pt; }
strong { color: var(--ink); font-weight: 600; }
a { color: var(--base); text-decoration: none; }

/* Title band */
.cover { background: var(--ink); color: var(--paper); margin: 0 -15mm 14pt; padding: 20mm 15mm 11mm;
         border-bottom: 4pt solid var(--accent); }
.cover .eyebrow { font-family: "Space Grotesk", sans-serif; font-size: 8.5pt; font-weight: 600; letter-spacing: 1.6pt;
                  text-transform: uppercase; color: #F0A060; margin-bottom: 6pt; }
.cover h1 { font-family: "Space Grotesk", sans-serif; font-size: 23pt; line-height: 1.15; margin: 0 0 6pt;
            color: var(--paper); font-weight: 700; }
.cover p { color: var(--onDark); font-size: 9pt; margin: 0 0 4pt; }
.cover p:first-of-type { font-size: 11.5pt; color: var(--paper); margin-bottom: 9pt; }
.cover p:first-of-type strong { color: var(--paper); font-weight: 500; }
.cover strong { color: var(--paper); }
.cover a { color: #F0A060; }
.cover code { background: rgba(255,255,255,.12); color: var(--paper); }

/* Headings */
h2 { font-family: "Space Grotesk", sans-serif; font-size: 15pt; font-weight: 700; color: var(--ink);
     margin: 18pt 0 7pt; padding-bottom: 4pt; border-bottom: 1.5pt solid var(--rule); break-after: avoid; }
h2 .num { display: inline-block; min-width: 19pt; color: var(--accent); }
h3 { font-family: "Space Grotesk", sans-serif; font-size: 11.5pt; font-weight: 600; color: var(--base);
     margin: 13pt 0 4pt; break-after: avoid; }
h1, h2, h3 { break-after: avoid; }

/* Summary card */
.summary { background: var(--tint); border-left: 4pt solid var(--accent); border-radius: 4pt;
           padding: 4pt 13pt 8pt; margin: 0 0 8pt; }
.summary h2 { border-bottom: none; margin-top: 8pt; color: var(--accent); font-size: 12pt; letter-spacing: 1.2pt;
              text-transform: uppercase; }
.summary table { background: var(--paper); }

/* Tables */
table { border-collapse: separate; border-spacing: 0; width: 100%; margin: 7pt 0 11pt; font-size: 8.5pt;
        border: 1px solid var(--rule); border-radius: 4pt; overflow: hidden; }
tr { break-inside: avoid; }
th { background: var(--ink); color: var(--paper); font-weight: 600; text-align: left; padding: 4.5pt 6pt;
     font-size: 8.2pt; }
td { padding: 3.8pt 6pt; border-top: 1px solid var(--rule); vertical-align: top; }
tbody tr:nth-child(even) td { background: #F6F9FB; }
td strong { color: var(--accent); }

/* Code, lists, quotes */
code { font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace; font-size: 8pt; background: var(--tint);
       color: #1F4E70; padding: 0.5pt 2.5pt; border-radius: 2pt; }
pre { background: var(--ink); color: var(--onDark); padding: 7pt 9pt; border-radius: 4pt; font-size: 8pt;
      white-space: pre-wrap; break-inside: avoid; }
pre code { background: none; color: inherit; padding: 0; }
ul, ol { margin: 3pt 0 7pt 15pt; padding: 0; }
li { margin: 1.5pt 0; }
li::marker { color: var(--accent); }
blockquote { margin: 6pt 0; padding: 4pt 10pt; border-left: 3pt solid var(--base); background: var(--tint);
             color: var(--soft); }
hr { border: none; border-top: 1px solid var(--rule); margin: 12pt 0; }
"""

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
body = markdown.markdown(src.read_text(encoding="utf-8"), extensions=["tables", "fenced_code", "sane_lists"])

# Title band: everything before the first section heading.
first = body.find("<h2")
head, rest = (body[:first], body[first:]) if first >= 0 else (body, "")
cover = f'<header class="cover"><div class="eyebrow">ARC improvement · technical report</div>{head}</header>'

# Numbered headings: "1. Problem" -> coloured number.
rest = re.sub(r"<h2>(\d+)\.\s*", r'<h2><span class="num">\1</span>', rest)

# Summary card: from the "Summary" heading to the next section heading.
m = re.search(r"<h2>Summary</h2>.*?(?=<h2)", rest, flags=re.S)
if m:
    rest = rest[:m.start()] + f'<section class="summary">{m.group(0)}</section>' + rest[m.end():]

dst.write_text(f"<!doctype html><html><head><meta charset='utf-8'><title>ARC report</title>"
               f"<style>{CSS}</style></head><body>{cover}{rest}</body></html>", encoding="utf-8")
print(dst)
