# Experiments: baseline vs. improved ARC on arc-bench-lite

Everything needed to reproduce the comparison in the report. No credentials are
stored in this repository; the model endpoint and key are read from an env file
you create yourself (see below).

## Layout

The scripts assume these directories are siblings (override any of them with the
env var shown):

| Directory | Contents | Override |
|---|---|---|
| `agentic-requirement-compiler/` | this repo (improved ARC) | `ARC_IMPROVED_DIR` |
| `arc-baseline/` | upstream ARC at `efe522b` (`git worktree add ../arc-baseline efe522b`) | `ARC_BASELINE_DIR` |
| `arc-bench-lite/` | <https://github.com/code-philia/arc-bench-lite> at `0413e34` | `ARC_BENCH_DIR` |
| `arc-experiments/` | run outputs + `arc.env` (never committed) | `ARC_EXP_ROOT` |

## Setup

```bash
# Python 3.12, Node 22, npm >= 11 (npm 10.9 crashes installing the template with "reading 'edgesOut'")
for d in agentic-requirement-compiler arc-baseline; do
  (cd $d && uv venv -p 3.12 .venv && uv pip install -p .venv/bin/python -e .)
done
(cd arc-bench-lite && npm ci && npx playwright install chromium)

mkdir -p arc-experiments && cat > arc-experiments/arc.env <<'EOF'
OPENAI_BASE_URL=https://api.arc-bench.com/v1
OPENAI_API_KEY=<your key>
VISUAL_BASE_URL=https://api.arc-bench.com/v1
VISUAL_API_KEY=<your key>
MODEL=deepseek-v4-pro
VISUAL_MODEL=kimi-k3
ARC_OPENAI_API_MODE=chat_completions
ARC_DEBUG=1
EOF
chmod 600 arc-experiments/arc.env
```

Both variants use the same model (`deepseek-v4-pro`) and the same vision model
(`kimi-k3`). The baseline's vision model is used only on demand during node
design; the improved variant prefetches every referenced screenshot.

## Running

```bash
cd agentic-requirement-compiler/experiments
./run_arc.sh baseline keep r1 34101      # <variant> <app> <run id> <port>
./run_arc.sh improved keep r1 34201
python3 eval_app.py ../../arc-experiments/runs/improved/keep/r1 keep --port 45000
python3 collect.py > ../../arc-experiments/results.tsv
```

* `run_arc.sh` runs `arc compile <bench>/<app>/requirements -o runs/<variant>/<app>/<run> --type web --clean`
  and writes `<run>.log` and `<run>.meta.json` (ARC commit, start/end, wall time, exit code).
* `eval_app.py` builds the frontend, starts the generated app with a fresh SQLite file and
  runs the bench's hidden Playwright tests with the official timeouts (`pw.config.cjs`:
  1 worker, 10 s test/expect, 15 s action, 30 s navigation). Output: `<run>.eval/summary.json`.
  Do not evaluate a workspace located under a dot-directory: Express `sendFile` refuses such
  paths and every client-side route returns 404.
* `collect.py` aggregates every run: wall time, model calls, input / cached / output tokens
  (from `.arc/model_usage.jsonl`), nodes passed / exhausted, hidden-test pass rate and cost.
* `run_queue.py jobs_final.json --cap 45` runs and evaluates a job list under a spend cap, starting
  jobs only where they fit into DeepSeek's off-peak hours. `ARC_VISUAL_ANALYSIS=0` in a job's `env`
  selects the contracts-only configuration (run ids `novis-*`).
* `watch_runs.sh` prints node results, finished runs and quota errors while runs are in flight.

## Cost accounting

`prices.json` holds USD per 1M tokens and the source URL / date of every price.
Cached input tokens are billed separately:
`cost = (input - cached) * input_price + cached * cached_price + output * output_price`.
DeepSeek bills peak (01-04 and 06-10 UTC, Mon-Fri) at twice the off-peak rate; `collect.py`
picks the rate per call from its UTC timestamp.

## Platform bundle (arc-bench.com)

```bash
./build_bundle.sh .. bundles/arc-improved.zip deepseek-v4-pro kimi-k3 0   # 0 = contracts-only
./simulate_platform.sh bundles/arc-improved.zip keep /tmp/platform-sim   # local dry run of the runner contract
```

The bundle is `src/` at the ZIP root (`main.py`, `requirements.txt`) plus
`submission_config.json`, which pins the model names because the platform injects only
`OPENAI_BASE_URL` / `OPENAI_API_KEY`. See `PLATFORM_NOTES.md` for the runner contract.
