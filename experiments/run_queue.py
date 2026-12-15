#!/usr/bin/env python3
"""Run a list of compile+evaluate jobs under a USD cap, at off-peak prices.

Usage: run_queue.py <jobs.json> [--cap USD] [--slots N] [--dry-run]

jobs.json: [{"variant": "baseline|improved", "app": "keep", "run": "r2", "est_usd": 1.3,
             "est_hours": 3, "env": {"ARC_VISUAL_ANALYSIS": "0"}}, ...]

A job starts only when (a) a slot and memory are free, (b) its estimated duration does not
overlap DeepSeek peak hours, (c) spend so far + estimates of running jobs + its own estimate
stay within the cap. Jobs whose meta file exists are skipped, so the queue can be restarted.
No new job starts once a run reports an exhausted balance. Paths: same env vars as run_arc.sh.
"""
import argparse
import json
import os
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import collect

HERE = Path(__file__).resolve().parent
EXP = Path(os.environ.get("ARC_EXP_ROOT", HERE.parents[1] / "arc-experiments"))
PRICES = collect.load_prices()


def overlaps_peak(start: datetime, hours: float) -> bool:
    card = PRICES["deepseek-v4-pro"]
    for minutes in range(0, int(hours * 60) + 1, 10):
        t = start + timedelta(minutes=minutes)
        if t.weekday() < 5 and any(a <= t.hour < b for a, b in card["peak_hours_utc"]):
            return True
    return False


def workspace(job: dict) -> Path:
    return EXP / "runs" / job["variant"] / job["app"] / job["run"]


def spent(job: dict) -> float:
    usage = workspace(job) / ".arc/model_usage.jsonl"
    if not usage.is_file():
        return 0.0
    rows = []
    for line in usage.read_text().splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass  # line still being written
    return collect.cost(rows, PRICES) or 0.0


def balance_exhausted(job: dict) -> bool:
    log = Path(str(workspace(job)) + ".log")
    return log.is_file() and "insufficient_balance" in log.read_text(errors="ignore")


def free_mb() -> int:
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable"):
            return int(line.split()[1]) // 1024
    return 0


def say(*parts) -> None:
    print(datetime.now(timezone.utc).strftime("%m-%d %H:%M"), *parts, flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs")
    ap.add_argument("--cap", type=float, default=45)
    ap.add_argument("--slots", type=int, default=5)
    ap.add_argument("--base-port", type=int, default=35000)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    jobs = json.loads(Path(args.jobs).read_text())
    lock = EXP / "eval.lock"
    running, stop = {}, False
    started = {i for i, j in enumerate(jobs) if Path(str(workspace(j)) + ".meta.json").exists()}
    say(f"{len(jobs)} jobs, {len(started)} already started, estimate "
        f"${sum(j['est_usd'] for j in jobs):.2f}, cap ${args.cap}")
    if args.dry_run:
        now = datetime.now(timezone.utc)
        for j in jobs:
            t = now
            while overlaps_peak(t, j["est_hours"]):
                t += timedelta(minutes=10)
            print(f"  {j['variant']:9}{j['app']:14}{j['run']:10} earliest {t:%a %H:%M} UTC  ${j['est_usd']}")
        return
    while True:
        for i, proc in list(running.items()):
            if proc.poll() is not None:
                j = jobs[i]
                del running[i]
                summary = Path(str(workspace(j)) + ".eval/summary.json")
                s = json.loads(summary.read_text()) if summary.is_file() else {}
                say("FINISHED", j["variant"], j["app"], j["run"], f"{s.get('passed')}/{s.get('total')}", f"${spent(j):.2f}")
        if not stop and any(balance_exhausted(jobs[i]) for i in started if jobs[i].get("run")):
            stop = True
            say("BALANCE EXHAUSTED: no new jobs will start")
        for i, j in enumerate(jobs):
            if stop or i in started or len(running) >= args.slots or free_mb() < 1500:
                continue
            committed = sum(max(spent(jobs[k]), jobs[k]["est_usd"]) if k in running else spent(jobs[k]) for k in started)
            if committed + j["est_usd"] > args.cap or overlaps_peak(datetime.now(timezone.utc), j["est_hours"]):
                continue
            port = args.base_port + 100 * i
            ws = workspace(j)
            script = (f'"{HERE}/run_arc.sh" {j["variant"]} {j["app"]} {j["run"]} {port}; '
                      f'flock "{lock}" python3 "{HERE}/eval_app.py" "{ws}" {j["app"]} --port {port + 50}')
            running[i] = subprocess.Popen(["bash", "-c", script], env={**os.environ, **j.get("env", {})},
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            started.add(i)
            say("STARTED", j["variant"], j["app"], j["run"], f"committed ${committed + j['est_usd']:.2f}")
            time.sleep(20)
        if not running:
            total = sum(spent(jobs[k]) for k in started)
            left = [j for i, j in enumerate(jobs) if i not in started]
            if stop or not any(total + j["est_usd"] <= args.cap for j in left):
                say(f"QUEUE DONE spent ${total:.2f}; not started:", [f"{j['variant']}/{j['app']}/{j['run']}" for j in left])
                return
        time.sleep(60)


if __name__ == "__main__":
    main()
