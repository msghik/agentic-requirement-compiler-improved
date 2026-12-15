#!/usr/bin/env bash
# Build an arc-bench.com upload bundle from an ARC checkout.
# Usage: build_bundle.sh <arc_repo_dir> <out.zip> [MODEL] [VISUAL_MODEL] [VISUAL_ANALYSIS: 1|0]
# Layout follows the platform contract (experiments/PLATFORM_NOTES.md): the contents
# of src/ at the ZIP root (main.py + requirements.txt), no .env, caches or venvs.
set -euo pipefail
ARC=$(cd "$1" && pwd); OUT=$(realpath -m "$2")
MODEL=${3:-deepseek-v4-pro}; VISUAL=${4:-kimi-k3}; VISION=${5:-1}
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
rsync -a --exclude '__pycache__' --exclude '.git' --exclude 'node_modules' --exclude '.env*' --exclude '*.egg-info' \
  "$ARC/src/" "$STAGE/"
cat > "$STAGE/submission_config.json" <<EOF
{"env": {"MODEL": "$MODEL", "VISUAL_MODEL": "$VISUAL", "ARC_OPENAI_API_MODE": "chat_completions", "ARC_VISUAL_ANALYSIS": "$VISION"},
 "arc_commit": "$(git -C "$ARC" rev-parse HEAD)"}
EOF
test -f "$STAGE/main.py" && test -f "$STAGE/requirements.txt"
rm -f "$OUT"
(cd "$STAGE" && zip -qr "$OUT" . -x '.env' '.env.local' '*/node_modules/*' '*.pyc')
echo "bundle: $OUT ($(du -h "$OUT" | cut -f1)) commit=$(git -C "$ARC" rev-parse --short HEAD) model=$MODEL visual=$VISUAL visual_analysis=$VISION"
