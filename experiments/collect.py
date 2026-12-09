#!/usr/bin/env python3
"""Aggregate ARC runs: wall time, model calls, token billing categories, pass rate.

Usage: collect.py [runs_dir] [--csv out.csv]
Token accounting: provider `prompt_tokens` INCLUDES cached tokens, so
  uncached_input = input_tokens - cached_tokens; cost uses the three categories
  (uncached input, cached input, output) without double counting.
Prices (USD / 1M tokens) are read from prices.json: {model: {input, cached, output}}.
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def stage_group(stage: str) -> str:
    s = stage.upper().replace("TESTGENERATOR", "TESTGEN")
    for key, name in (("VISUAL", "visual"), ("DATABASE", "database"), ("JSON_REPAIR", "json_repair"),
                      ("TESTGEN", "test_gen"), ("TDD", "tdd"),
                      ("DESIGN", "design"), ("INTERFACE", "design"), ("SHARED", "shared")):
        if key in s:
            return name
    return "other"


def load_prices() -> dict:
    p = HERE / "prices.json"
    return json.loads(p.read_text()) if p.is_file() else {}


def _rate(price: dict, timestamp: str | None) -> dict:
    """Pick the applicable rate card; peak/off-peak by the call's UTC timestamp."""
    if "peak" not in price:
        return price
    from datetime import datetime, timezone
    try:
        when = datetime.fromisoformat(str(timestamp)).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return price["peak"]  # conservative when the time is unknown
    weekday_ok = when.weekday() < 5 or not price.get("peak_weekdays_only", True)
    in_peak = weekday_ok and any(start <= when.hour < end for start, end in price.get("peak_hours_utc", []))
    return price["peak"] if in_peak else price["offpeak"]


def cost(rows: list[dict], prices: dict) -> float | None:
    total = 0.0
    for r in rows:
        price = prices.get(r.get("model") or "")
        if not price:
            return None
        rate = _rate(price, r.get("timestamp"))
        inp, cached, out = (r.get("input_tokens") or 0), (r.get("cached_tokens") or 0), (r.get("output_tokens") or 0)
        total += ((inp - cached) * rate["input"] + cached * rate["cached"] + out * rate["output"]) / 1e6
    return round(total, 4)


def summarize(meta_path: Path, prices: dict) -> dict:
    meta = json.loads(meta_path.read_text())
    ws = Path(str(meta_path)[: -len(".meta.json")])
    usage = ws / ".arc/model_usage.jsonl"
    rows = [json.loads(l) for l in usage.read_text().splitlines() if l.strip()] if usage.is_file() else []
    by_stage = defaultdict(lambda: [0, 0, 0, 0])
    for r in rows:
        g = by_stage[stage_group(r.get("stage", ""))]
        g[0] += 1; g[1] += r.get("input_tokens") or 0; g[2] += r.get("cached_tokens") or 0; g[3] += r.get("output_tokens") or 0
    ev = Path(str(ws) + ".eval/summary.json")
    evs = json.loads(ev.read_text()) if ev.is_file() else {}
    log = Path(str(ws) + ".log")
    text = log.read_text(errors="ignore") if log.is_file() else ""
    return {
        "variant": meta["variant"], "app": meta["app"], "run": meta["run"], "arc_commit": meta.get("arc_commit", "")[:10],
        "elapsed_s": meta.get("elapsed_s"), "exit_code": meta.get("exit_code"),
        "calls": len(rows),
        "input_tokens": sum(r.get("input_tokens") or 0 for r in rows),
        "cached_tokens": sum(r.get("cached_tokens") or 0 for r in rows),
        "output_tokens": sum(r.get("output_tokens") or 0 for r in rows),
        "incomplete_usage": sum(any(r.get(k) is None for k in ("input_tokens", "output_tokens", "cached_tokens")) for r in rows),
        "cost_usd": cost(rows, prices),
        "nodes_passed": len(re.findall(r"Node passed build and all scheduled", text)),
        "nodes_exhausted": len(re.findall(r"TDD exhausted", text)),
        "passed": evs.get("passed"), "total": evs.get("total"), "pass_rate": evs.get("pass_rate"),
        "eval_stage": evs.get("stage"),
        "by_stage": {k: dict(zip(("calls", "input", "cached", "output"), v)) for k, v in sorted(by_stage.items())},
    }


def main() -> None:
    args = sys.argv[1:]
    out_csv = None
    if "--csv" in args:
        i = args.index("--csv"); out_csv = args[i + 1]; del args[i:i + 2]
    runs = Path(args[0]) if args else Path(os.environ.get("ARC_EXP_ROOT", HERE.parents[1] / "arc-experiments")) / "runs"
    prices = load_prices()
    rows = [summarize(p, prices) for p in sorted(runs.glob("*/*/*.meta.json"))]
    cols = ["variant", "app", "run", "arc_commit", "elapsed_s", "calls", "input_tokens", "cached_tokens",
            "output_tokens", "incomplete_usage", "cost_usd", "nodes_passed", "nodes_exhausted", "passed", "total", "pass_rate"]
    print("\t".join(cols))
    for r in rows:
        print("\t".join(str(r.get(c, "")) for c in cols))
    if out_csv:
        with open(out_csv, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols + ["by_stage"])
            w.writeheader()
            for r in rows:
                w.writerow({**{c: r.get(c) for c in cols}, "by_stage": json.dumps(r["by_stage"])})


if __name__ == "__main__":
    main()
