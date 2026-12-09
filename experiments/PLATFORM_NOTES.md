# arc-bench.com platform contract (extracted 2026-12-09 from the site's public JS bundle docs)

Competitions (ids in site bundle): `arc-bench-competition` (label "ARC-Bench: Web Application",
source `arc-bench-web`, original full tasks) and `arc-bench-beta` ("ARC-Bench Beta: Web Application":
"Revised requirements and tests based on the original ARC-Bench. Includes six regular web application
tasks with publicly available requirement documents and tests"). Also: arc-bench-lite, practice sets.

## Bundle
- ZIP whose root contains `main.py` + `requirements.txt` (Python). Exclude node_modules, .venv, .git, .env.
- `zip -r agent.zip . -x 'agent.zip' '.env' '.env.local' 'node_modules/*' '.venv/*' '.git/*' '__pycache__/*'`

## Invocation
- cwd `/workspace/template` (scaffold already present = application root).
- `python3 /workspace/submission/main.py /tmp/arcbench/requirements-source --output-dir /workspace/template`
- Positional arg = requirements directory (requirements.yaml + reference/). `--type` not always passed;
  `ARCBENCH_TASK_TYPE` = web|cli|android.
- Requirement format: `description: {text, image: [{id, reference, page}]}`, steps with Given/When/Then,
  `references: [\ref[image](IMG-...)]`. Legacy scalar descriptions still valid.

## Output
- Runnable app in --output-dir; exit 0. Runner builds frontend and starts backend on 0.0.0.0:3000,
  or runs `deploy.sh` if present (must honor HOST/PORT and keep server running).
- After exit the platform runs its own tests; SDK events do not replace them.

## Models / env
- Must use injected `OPENAI_BASE_URL`, `OPENAI_API_KEY` (billing proxy, temp key). Do not override with .env.
- `MODEL`, `VISUAL_MODEL` are legacy hints (may be absent) -> pin model names in code.
- Other env: ARCBENCH_PROJECT_DIR/OUTPUT_DIR, ARCBENCH_SUBMISSION_DIR, ARCBENCH_ARC_DIR,
  ARCBENCH_RUNNER_EVENTS_PATH, ARCBENCH_TRACEABILITY_DIR.
- Cost is computed by the proxy from each request's `model` + `usage` with site prices.
