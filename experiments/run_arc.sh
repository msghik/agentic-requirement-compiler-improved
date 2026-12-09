#!/usr/bin/env bash
# Usage: run_arc.sh <variant: baseline|improved> <app> <run_id> <port>
# Compiles one bench-lite app with the given ARC variant and records wall time.
set -u
VARIANT=$1; APP=$2; RUN=$3; PORT=$4
# Paths (override with env vars). Default layout, all siblings of this repo:
#   <parent>/agentic-requirement-compiler (this repo, improved)  <parent>/arc-baseline (upstream efe522b)
#   <parent>/arc-bench-lite  <parent>/arc-experiments (run outputs + arc.env with credentials, never committed)
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PARENT=$(cd "$HERE/../.." && pwd)
EXP=${ARC_EXP_ROOT:-$PARENT/arc-experiments}
BENCH=${ARC_BENCH_DIR:-$PARENT/arc-bench-lite}
BASELINE=${ARC_BASELINE_DIR:-$PARENT/arc-baseline}
IMPROVED=${ARC_IMPROVED_DIR:-$(cd "$HERE/.." && pwd)}
case $VARIANT in
  baseline) ARC=$BASELINE ;;
  improved) ARC=$IMPROVED ;;
  *) echo "bad variant"; exit 2 ;;
esac
OUT=$EXP/runs/$VARIANT/$APP/$RUN
mkdir -p "$(dirname "$OUT")"
export ARC_ENV_FILE=${ARC_ENV_FILE:-$EXP/arc.env}
START=$(date +%s)
echo "{\"variant\":\"$VARIANT\",\"app\":\"$APP\",\"run\":\"$RUN\",\"port\":$PORT,\"arc_commit\":\"$(git -C $ARC rev-parse HEAD)\",\"start\":$START}" > "$OUT.meta.json"
"$ARC/.venv/bin/arc" compile "$BENCH/arc-bench/$APP/requirements" -o "$OUT" --type web --port "$PORT" --clean > "$OUT.log" 2>&1
CODE=$?
END=$(date +%s)
python3 - "$OUT.meta.json" $END $CODE <<'PY'
import json,sys
p,end,code=sys.argv[1],int(sys.argv[2]),int(sys.argv[3])
m=json.load(open(p)); m.update(end=end,elapsed_s=end-m["start"],exit_code=code); json.dump(m,open(p,"w"),indent=1)
PY
echo "done $VARIANT $APP $RUN exit=$CODE elapsed=$((END-START))s"
