#!/usr/bin/env bash
# Simulate the arc-bench.com runner locally (see PLATFORM_NOTES.md):
#   fresh venv for the bundle, scaffold pre-placed in the output dir, only the
#   injected OPENAI_* variables (no MODEL, no .env), fixed CLI arguments.
# Usage: simulate_platform.sh <bundle.zip> <app> <work_dir>
set -euo pipefail
ZIP=$(realpath "$1"); APP=$2; WORK=$(realpath -m "$3")
# Paths (override with env vars). Default layout, all siblings of this repo:
#   <parent>/agentic-requirement-compiler (this repo, improved)  <parent>/arc-baseline (upstream efe522b)
#   <parent>/arc-bench-lite  <parent>/arc-experiments (run outputs + arc.env with credentials, never committed)
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PARENT=$(cd "$HERE/../.." && pwd)
EXP=${ARC_EXP_ROOT:-$PARENT/arc-experiments}
BENCH=${ARC_BENCH_DIR:-$PARENT/arc-bench-lite}
BASELINE=${ARC_BASELINE_DIR:-$PARENT/arc-baseline}
IMPROVED=${ARC_IMPROVED_DIR:-$(cd "$HERE/.." && pwd)}
rm -rf "$WORK"; mkdir -p "$WORK/submission" "$WORK/template"
(cd "$WORK/submission" && unzip -q "$ZIP")
cp -r "$WORK/submission/arc-template/templates/web-react-express/." "$WORK/template/"
cp -r "$BENCH/arc-bench/$APP/requirements" "$WORK/requirements-source"
uv venv -q -p 3.12 "$WORK/venv"
uv pip install -q -p "$WORK/venv/bin/python" -r "$WORK/submission/requirements.txt"
BASE_URL=$(grep -E '^OPENAI_BASE_URL=' "$EXP/arc.env" | cut -d= -f2-)
API_KEY=$(grep -E '^OPENAI_API_KEY=' "$EXP/arc.env" | cut -d= -f2-)
cd "$WORK/template"
env -i PATH="$PATH" HOME="$HOME" OPENAI_BASE_URL="$BASE_URL" OPENAI_API_KEY="$API_KEY" \
  ARCBENCH_TASK_TYPE=web ARCBENCH_PROJECT_DIR="$WORK/template" ARCBENCH_OUTPUT_DIR="$WORK/template" \
  ARCBENCH_SUBMISSION_DIR="$WORK/submission" \
  "$WORK/venv/bin/python" "$WORK/submission/main.py" "$WORK/requirements-source" --output-dir "$WORK/template"
