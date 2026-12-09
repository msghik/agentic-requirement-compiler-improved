#!/usr/bin/env bash
# Emit one line per notable event across all runs: run finished, node passed /
# TDD exhausted, quota/transport errors, tracebacks, and low memory.
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "${ARC_EXP_ROOT:-$(cd "$HERE/../.." && pwd)/arc-experiments}/runs" || exit 1
P="Node passed|TDD exhausted|Failed stage|Traceback|insufficient_quota|MODEL_TRANSPORT"
declare -A seen done_
for log in */*/*.log; do seen[$log]=$(tr '\r' '\n' < "$log" | grep -cE "$P"); done
for meta in */*/*.meta.json; do grep -q '"end"' "$meta" && done_[$meta]=1; done
while true; do
  for log in */*/*.log; do
    n=$(tr '\r' '\n' < "$log" | grep -cE "$P")
    if [ "${seen[$log]:-0}" != "$n" ]; then
      tr '\r' '\n' < "$log" | grep -E "$P" | tail -n $((n-${seen[$log]:-0})) | sed "s|^|${log%.log}: |" | cut -c1-170
      seen[$log]=$n
    fi
  done
  for meta in */*/*.meta.json; do
    if [ -z "${done_[$meta]:-}" ] && grep -q '"end"' "$meta"; then
      done_[$meta]=1
      echo "RUN FINISHED ${meta%.meta.json}: $(python3 -c "import json;m=json.load(open('$meta'));print('elapsed',m['elapsed_s'],'s exit',m['exit_code'])")"
    fi
  done
  avail=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
  [ "$avail" -lt 800 ] && echo "LOW MEMORY: ${avail} MB available"
  sleep 45
done
