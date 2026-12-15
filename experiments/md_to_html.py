#!/usr/bin/env python3
"""Render a Markdown report to print-ready HTML (then: node html_to_pdf.cjs in.html out.pdf).

Usage: md_to_html.py <in.md> <out.html>      requires: pip install markdown
"""
import sys
from pathlib import Path

import markdown

CSS = """
@page { size: A4; margin: 18mm 16mm; }
body { font-family: "DejaVu Sans", "Helvetica", sans-serif; font-size: 10pt; line-height: 1.45; color: #1a1a1a; }
h1 { font-size: 18pt; margin: 0 0 6pt; }
h2 { font-size: 13pt; margin: 16pt 0 4pt; border-bottom: 1px solid #ccc; padding-bottom: 2pt; }
h3 { font-size: 11pt; margin: 12pt 0 3pt; }
table { border-collapse: collapse; margin: 6pt 0 10pt; font-size: 8.8pt; width: 100%; }
th, td { border: 1px solid #bbb; padding: 3pt 5pt; vertical-align: top; text-align: left; }
th { background: #f0f0f0; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 8.6pt; background: #f4f4f4; padding: 0 2pt; }
pre { background: #f4f4f4; padding: 6pt; font-size: 8.4pt; white-space: pre-wrap; }
ul { margin: 3pt 0 6pt 14pt; padding: 0; }
li { margin: 1pt 0; }
"""

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
body = markdown.markdown(src.read_text(encoding="utf-8"), extensions=["tables", "fenced_code", "sane_lists"])
dst.write_text(f"<!doctype html><html><head><meta charset='utf-8'><style>
h1,h2,h3{break-after:avoid;page-break-after:avoid} tr{break-inside:avoid}{CSS}</style></head>"
               f"<body>{body}</body></html>", encoding="utf-8")
print(dst)
