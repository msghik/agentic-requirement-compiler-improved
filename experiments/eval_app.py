#!/usr/bin/env python3
"""Evaluate one ARC-generated workspace against the hidden arc-bench-lite tests.

Usage: eval_app.py <workspace_dir> <app> [--port N]

Steps (mirrors the generated template README / arc-bench README):
  1. npm run build in frontend/ (static assets served by the backend)
  2. start backend with PORT and a *fresh* ARC_DB_FILE (seed data initialised by
     the app's own bootstrap; db:seed is run first when available)
  3. run the bench Playwright suite with the official timing settings
  4. write <workspace>.eval/summary.json with per-test outcomes
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH = Path(os.environ.get("ARC_BENCH_DIR", HERE.parents[1] / "arc-bench-lite"))


def wait_port(port: int, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket() as s:
            s.settimeout(1)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.5)
    return False


def usable_port(port: int) -> int:
    """Return port, or the next one that can be bound (requested ports may be taken by other processes)."""
    for candidate in range(port, port + 50):
        with socket.socket(socket.AF_INET6) as s:
            try:
                s.bind(("::", candidate))
                return candidate
            except OSError:
                continue
    raise SystemExit(f"no free port in {port}-{port + 49}")


def run(cmd: list[str], cwd: Path, env: dict, log, timeout: int = 900) -> int:
    log.write(f"\n$ {' '.join(cmd)}  (cwd={cwd})\n")
    log.flush()
    try:
        return subprocess.run(cmd, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                              timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        log.write("TIMEOUT\n")
        return 124


def collect(results_path: Path) -> list[dict]:
    if not results_path.is_file():
        return []
    data = json.loads(results_path.read_text())
    tests = []

    def walk(suite, file=None):
        file = suite.get("file") or file
        for spec in suite.get("specs", []):
            for t in spec.get("tests", []):
                res = (t.get("results") or [{}])[-1]
                err = (res.get("error") or {}).get("message", "")
                tests.append({"file": spec.get("file") or file, "title": spec.get("title"),
                              "status": res.get("status", "skipped"),
                              "ok": t.get("status") == "expected",
                              "duration_ms": res.get("duration"),
                              "error": err[:600]})
        for child in suite.get("suites", []):
            walk(child, file)

    for suite in data.get("suites", []):
        walk(suite)
    return tests


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("workspace")
    ap.add_argument("app")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--tag", default="eval")
    args = ap.parse_args()

    ws = Path(args.workspace).resolve()
    if any(part.startswith(".") for part in ws.parts):
        # Express res.sendFile 404s on dotted path segments, so every SPA route
        # would look broken; refuse instead of reporting a misleading score.
        print(f"refusing to evaluate {ws}: path contains a dot-directory", file=sys.stderr)
        return 2
    out = Path(str(ws) + f".{args.tag}")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    port = args.port or (40000 + os.getpid() % 20000)
    log = (out / "eval.log").open("w")
    env = {**os.environ}
    summary: dict = {"workspace": str(ws), "app": args.app, "port": port, "stage": "start"}
    server = None
    try:
        fe, be = ws / "frontend", ws / "backend"
        if not be.is_dir():
            summary["stage"] = "no_backend"
            return 0
        for pkg in (be, fe):
            if pkg.is_dir() and not (pkg / "node_modules").is_dir():
                run(["npm", "install", "--no-audit", "--no-fund"], pkg, env, log)
        if fe.is_dir():
            code = run(["npm", "run", "build"], fe, env, log)
            summary["frontend_build_exit"] = code
        db = out / "bench.db"
        senv = {**env, "PORT": str(port), "ARC_DB_FILE": str(db), "NODE_ENV": "production"}
        scripts = json.loads((be / "package.json").read_text()).get("scripts", {})
        if "db:seed" in scripts:
            summary["seed_exit"] = run(["npm", "run", "db:seed"], be, senv, log, timeout=300)
        port = usable_port(port)
        senv["PORT"] = str(port)
        summary["port"] = port
        slog = (out / "server.log").open("w")
        server = subprocess.Popen(["npm", "start"], cwd=be, env=senv, stdout=slog,
                                  stderr=subprocess.STDOUT, start_new_session=True)
        if not wait_port(port, 180):
            summary["stage"] = "server_not_listening"
            return 0
        summary["stage"] = "tests"
        tdir = BENCH / "arc-bench" / args.app / "tests"
        penv = {**env, "ARC_BENCH_TEST_DIR": str(tdir), "ARC_BENCH_BASE_URL": f"http://127.0.0.1:{port}/",
                "ARC_EVAL_OUT": str(out), "NODE_PATH": str(BENCH / "node_modules")}
        t0 = time.time()
        summary["playwright_exit"] = run(
            ["node", str(BENCH / "node_modules/@playwright/test/cli.js"), "test",
             "--config", str(HERE / "pw.config.cjs")], BENCH, penv, log, timeout=3600)
        summary["test_seconds"] = round(time.time() - t0, 1)
        summary["stage"] = "done"
    finally:
        if server is not None:
            try:
                os.killpg(server.pid, signal.SIGTERM)
                server.wait(10)
            except Exception:
                try:
                    os.killpg(server.pid, signal.SIGKILL)
                except Exception:
                    pass
        tests = collect(out / "results.json")
        total_expected = sum(1 for p in (BENCH / "arc-bench" / args.app / "tests").glob("*.spec.ts")
                             for line in p.read_text().splitlines() if line.lstrip().startswith("test("))
        summary["tests"] = tests
        summary["passed"] = sum(t["ok"] for t in tests)
        summary["total"] = max(len(tests), total_expected)
        summary["pass_rate"] = round(summary["passed"] / summary["total"], 4) if summary["total"] else 0.0
        (out / "summary.json").write_text(json.dumps(summary, indent=1))
        print(json.dumps({k: summary[k] for k in ("app", "stage", "passed", "total", "pass_rate")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
