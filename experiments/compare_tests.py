#!/usr/bin/env python3
"""Per-test comparison of evaluated runs.

Usage: compare_tests.py <run_dir> [<run_dir> ...]   (each with a sibling <run_dir>.eval/summary.json)
Prints one row per hidden test with a pass mark per run, then the totals.
"""
import json
import sys
from pathlib import Path

runs = sys.argv[1:]
results = []
for run in runs:
    summary = Path(run.rstrip("/") + ".eval") / "summary.json"
    results.append({t["title"]: t["ok"] for t in json.loads(summary.read_text())["tests"]})
titles = sorted(set().union(*results))
labels = ["/".join(Path(r).parts[-3:]) for r in runs]
for i, label in enumerate(labels):
    print(f"col {i}: {label}")
for title in titles:
    marks = " ".join("✓" if res.get(title) else "·" for res in results)
    print(f"{marks}  {title}")
print("total:", " ".join(f"{sum(res.values())}/{len(res)}" for res in results))
