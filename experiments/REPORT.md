# Closing the requirement-to-test semantic gap in ARC

**Interaction contracts and transport hardening for the ARC requirement compiler**

Code: https://github.com/msghik/agentic-requirement-compiler-improved, branch `arc-improved`
(evaluated code at commit `d5bec72`; the unmodified baseline is branch `baseline`, commit `efe522b`).
Base versions: ARC `efe522b` (code-philia/agentic-requirement-compiler), arc-bench-lite `0413e34`.
Status of this document: interim report, 2026-12-09. Items marked **pending** are blocked on
API credit or platform access (§7).

## 1. Problem and hypothesis

ARC compiles a requirement tree into a web application. For every leaf it designs
interfaces, generates its **own** tests, and iterates TDD until they pass. arc-bench-lite
scores the result with **hidden** Playwright scenarios that locate controls by ARIA role,
accessible name and containment, e.g. *the `Undo` button inside the `Note deleted` status*.

Baseline observation (`keep`, pilot and two repeats): every node passed ARC's own tests, yet
4–5 of 14 hidden tests failed. Tracing each failure (Playwright error context, page snapshot,
trace, generated source) showed one recurring cause: the app implemented the behaviour but not
the **interaction surface** the requirement text describes.

* `REQ-2.4`: "Undo … within the Note deleted notification". The baseline rendered `Undo` beside
  the status, not inside it. ARC's own test only checked that both existed, so the node "passed".
* A first improved variant (v1) that gave screenshots more weight scored **0/14**: the model copied
  the *look* of "Take a note" (an input-like bar) and built a textbox, while the requirement says
  users *click* it. Every scenario starts there.
* `stackoverflow`: the requirement says the banner offers "Log in and Sign up for anonymous visitors,
  or the registered email for a signed-in account". The baseline displayed the email as plain text,
  and the shared sign-in step of 21/26 tests requires it to be an action.

**Hypothesis.** The dominant loss is a semantic gap. The interaction contract (roles, accessible
names, containment, states) is implicit in prose, so neither the implementation nor ARC's
self-generated tests pin it down. Extracting that contract explicitly before design, and ranking
requirement text above screenshot appearance, should raise the hidden pass rate at small cost. It
needs no knowledge of the hidden tests: the extractor sees only the requirement YAML.

## 2. Method (changes to ARC `efe522b`)

| # | Change | Files | Targets |
|---|---|---|---|
| 1 | Normalise bench-lite structured descriptions (`{text, image[]}`) into text plus an explicit list of visual references. The baseline never parses them, so it never sees the screenshots | `core/files.py` | pass rate |
| 2 | **Interaction contracts.** One model call per ≤8 leaves extracts `{role, accessible_name, within, states, evidence}` for each control the text mentions. Output is sanitised to valid ARIA roles, cached per requirement revision, and attached to leaves without `interactions`; design, test and TDD prompts already consume that field | `core/interaction_contracts.py`, `core/workflow.py` | pass rate |
| 3 | Visual rule: roles, names and containment come from the text and contracts, never from how a screenshot draws a control | `agents/context/pipeline.py` | pass rate |
| 4 | Visual prefetch: analyse all referenced screenshots concurrently, overlapped with database preparation. `max_tokens` is raised and doubled on truncation, because kimi-k3 returned empty `finish_reason=length` replies at the gateway default. `ARC_VISUAL_ANALYSIS=0` switches screenshot analysis off | `core/visual_analysis.py`, `core/workflow.py` | time, ablation |
| 5 | Graceful stop when model transport is exhausted: the task stays PENDING and the queue is saved (`--resume`), instead of a traceback. Prefetch is cancelled if DB preparation fails | `core/workflow.py` | stability |
| 6 | Retry gateway transport failures disguised as HTTP 400 (HTTP/2 `PROTOCOL_ERROR`; proxied `read tcp … connection reset by peer`). The OpenAI SDK never retries 400s | `agents/model/retries.py`, `agents/model/native_openai.py` | stability |
| 7 | Accept tool-call JSON preceded by leaked reasoning (`…</think>`) or a single code fence, instead of spending a protocol-repair round. Prose-only replies are still rejected | `agents/model/tool_sequence.py` | cost, stability |
| 8 | Billing stop: on HTTP 402 or 429 `insufficient_quota`/`balance`, stop after the current task with the queue resumable, rather than failing every remaining node | `agents/model/retries.py`, `core/workflow.py` | stability |
| 9 | Platform packaging: `submission_config.json` pins model names, because the platform injects only base URL and key | `main.py`, `experiments/build_bundle.sh` | generalisation |

Changes 6–8 were found during the evaluation itself (§4.4) and landed after the main improved
runs. Each run's commit is recorded in `<run>.meta.json`.

## 3. Experimental setup

* **Benchmark:** arc-bench-lite `0413e34`. Valid results exist for `keep` (14 hidden tests),
  `bookstack` (19) and `stackoverflow` (26). Pending: `prestashop` (28), `ctrip` (45), `12306` (47).
* **Evaluation (`eval_app.py`):** fresh SQLite database; frontend built; backend serves on one port.
  Playwright uses the official settings (1 worker, 10 s test/expect, 15 s action, 30 s navigation).
  Two evaluations of the same app gave identical results (`stackoverflow` baseline: 5/26 both times).
* **Model (fixed for both variants):** `deepseek-v4-pro` via the arc-bench gateway
  (`chat_completions`). Vision is `kimi-k3`; only the improved variant calls it (change 1). ARC
  defaults otherwise: 12 agent steps, 4 TDD rounds, 3 protocol repairs.
* **Variants:**
    * **baseline** = upstream `efe522b`;
    * **improved** = changes 1–5 (`907c810`; later runs include 6–8);
    * **contracts-only** = improved with `ARC_VISUAL_ANALYSIS=0`.
* **Execution:** baseline and improved ran as concurrent pairs on the same 8-core machine (6–8 runs
  in parallel), so gateway incidents hit both variants.

## 4. Results

### 4.1 Pass rate (hidden tests)

| App | Baseline | Improved | Contracts-only |
|---|---|---|---|
| keep (14) | 10, 9 (pilot¹ 9) | **13, 13** | 12² |
| bookstack (19) | 3 | **10** | — |
| stackoverflow (26) | 5 | **7** | — |
| prestashop / ctrip / 12306 | pending | pending | — |

¹ The pilot stopped at 6/7 nodes (quota). ² Only 6/7 nodes were built (billing stop, §4.4).

Per-test comparison (`compare_tests.py`):

* **keep.** The three `REQ-2.4` delete/undo tests fail in every baseline run and pass in every
  improved run. The contract places `Undo` and `Dismiss notification` *within* the `Note deleted`
  status. `REQ-2.5 Keep a deleted note in Trash after reload` shows the same pattern. Both
  variants always fail `REQ-4.1 Choose a suggested label filter` (§6).
* **bookstack.** Improved passes 8 tests the baseline fails: remember-me login, return from
  shelves, item identity, cancel flows, open from global list. The baseline passes one test the
  improved run fails (`Save a new book`). 8 tests fail in both: page/chapter editing and
  dashboard regions. The baseline also exhausted TDD on 3 nodes (seeded admin login returned 401);
  the improved run exhausted none.
* **stackoverflow.** The shared sign-in helper requires (a) the registered email as a banner action
  and (b) a `Question feed` in a `main` with a single `h1` such as *Home* or *Questions*. Improved
  satisfies (a): its contract derived `button "{registered email}" within banner` from the
  requirement text, which adds `Reject wrong password` and `Reject duplicate email`. Neither variant
  renders (b), which the requirement text never states, so 19 tests stay masked for both.

### 4.2 Cost

**Prices** (USD per 1M tokens), fetched 2026-12-09:

| Model | Input (cache miss) | Cached input | Output | Source |
|---|---|---|---|---|
| deepseek-v4-pro | 1.32 peak / 0.66 off-peak | 0.044 / 0.022 | 3.96 / 1.98 | api-docs.deepseek.com/quick_start/pricing. Peak is 01–04 and 06–10 UTC, Mon–Fri |
| kimi-k3 | 3.00 | 0.30 | 15.00 | **Unverified.** The official table at platform.kimi.ai/docs/pricing/chat renders client-side (empty when fetched); value taken from secondary sources |

**Calculation.** Provider `prompt_tokens` (`input` below) **include** cached tokens. Cost per call
is `(input − cached)·p_in + cached·p_cached + output·p_out`, with the DeepSeek peak or off-peak
rate chosen from the call's UTC timestamp. Kimi cache-write charges are not modelled. Raw usage is
kept per run in `.arc/model_usage.jsonl`.

| Run | Calls | Input | Cached | Output | Cost | of which vision | of which contracts |
|---|---|---|---|---|---|---|---|
| keep baseline r1 | 53 | 1.21M | 0.20M | 0.44M | $1.66 | 0 | 0 |
| keep baseline r2 | 52 | 1.00M | 0.17M | 0.34M | $1.23 | 0 | 0 |
| keep improved r1 | 65 | 1.30M | 0.17M | 0.51M | $2.48 | $0.70 | $0.14 |
| keep improved r2 | 62 | 1.11M | 0.15M | 0.44M | $1.79 | $0.32 | $0.07 |
| keep contracts-only² | 48 | 0.91M | 0.14M | 0.37M | $1.24 | 0 | incl. |
| bookstack baseline | 141 | 4.14M | 0.48M | 0.96M | $4.44 | 0 | 0 |
| bookstack improved | 135 | 3.87M | 0.39M | 0.85M | $5.49 | $1.52 | $0.29 |
| stackoverflow baseline | 131 | 4.84M | 0.47M | 0.94M | $4.85 | 0 | 0 |
| stackoverflow improved | 147 | 5.53M | 0.43M | 1.18M | $7.15 | $1.42 | $0.29 |

* **keep:** mean $1.45 (baseline) vs $2.14 (improved), **+47 %**.
* **bookstack:** +24 %. **stackoverflow:** +47 %.
* **Where the extra cost comes from:** almost all of it is kimi-k3 screenshot analysis, at 18–28 %
  of improved cost. Contracts cost 4–6 %. Excluding vision, improved DeepSeek spend is within the
  baseline's run-to-run range on keep, and lower on bookstack ($3.97 vs $4.44).
* **Cost per hidden test passed:**

  | App | Baseline | Improved |
  |---|---|---|
  | keep | $0.153 | $0.165 |
  | bookstack | $1.48 | $0.55 |
  | stackoverflow | $0.97 | $1.02 |

  Contracts-only on keep: $0.103.

### 4.3 Time

| App | Baseline | Improved |
|---|---|---|
| keep | 9820 s, 6701 s | 9675 s, 7515 s |
| bookstack | 21476 s | 16736 s |
| stackoverflow | 20238 s | 22580 s |

Wall times are dominated by model latency and machine sharing (6–8 parallel runs), so differences
within ±20 % are noise. Visual prefetch overlaps screenshot analysis with DB preparation, so the
up-front vision calls add little wall time. On bookstack the improved run finished 22 % faster
because no node exhausted TDD.

### 4.4 Stability

| Event | Baseline | Improved |
|---|---|---|
| Valid comparison runs | keep ×2, bookstack, stackoverflow³ | keep ×2, bookstack, stackoverflow³ |
| Crash before first node | 1: keep r2, HTTP 400 `PROTOCOL_ERROR` in DB preparation after 135 s | 0 |
| Nodes failing ARC's own tests (TDD exhausted) | 3 (bookstack) | 0 |
| Gateway-wide resets (12:13, 12:21 UTC) | 1 lost round in each concurrent run | same; fixed afterwards by change 6 |
| Quota / billing exhaustion | pilot stopped mid-node (429) | v1 traceback (429), fixed by change 5; 402 handled by change 8 |

³ Excluding the runs cut off when the key's balance ran out (HTTP 402, 16:45 UTC, total spend
$48.50): `keep` r3, `prestashop` r1 and `ctrip` r1 for both variants. The `keep` r3 apps were
interrupted inside the last node and score 2/14 (baseline) and 8/14 (improved), because the
half-applied edits broke features that had passed. They measure the interruption, not the variant.
Before change 8, ARC kept scheduling nodes after the 402 and recorded each one as failed (210
failed calls in one run).

**Variation.** On keep, the hidden score ranges 9–10 for baseline and 13–13 for improved (n = 2).
The other apps have n = 1, so their differences (+7 and +2 tests) are single observations.

## 5. Online competitions (pending)

The bundle `experiments/bundles/arc-improved.zip` is built at commit `90a8778`, with config
`MODEL=deepseek-v4-pro`, `VISUAL_MODEL=kimi-k3`, `ARC_OPENAI_API_MODE=chat_completions`. It
follows the platform contract (`PLATFORM_NOTES.md`). A local dry run of the runner
(`simulate_platform.sh`, at commit `907c810`) confirmed EVOLUTION mode, use of the injected `OPENAI_*`
variables only, and the model pin.
Submission to "ARC-Bench: Web Application" and "ARC-Bench Beta" needs the account owner;
links and scores are pending.

## 6. Failure analysis and limitations

* **Tests demand structure that the text does not.** keep `REQ-4.1 label filter`: the chooser is
  built as a group, which the test helper rejects. stackoverflow: a single page `h1`. Fixing these
  would mean reading the hidden tests, so they are deliberately not targeted. They bound what any
  text-driven method can reach.
* **bookstack editing flows** (pages, chapters, dashboard) fail for both variants. The cause was
  not analysed in depth (time and budget).
* **Cost.** The full improved variant spends 24–47 % more, almost entirely on screenshot analysis.
  The contracts-only ablation keeps 12/14 on keep at baseline cost. It is the better
  cost/benefit configuration, but it rests on one run.
* **Few repeats.** n = 2 on keep and n = 1 elsewhere; the budget ran out (§4.4). Three apps have
  no comparison yet.
* **Unverified price.** The kimi-k3 price comes from secondary sources and affects only the
  improved variant's vision cost.
* **Debugging pitfall.** An early evaluation copied a workspace under a dot-directory. Express
  `sendFile` then returns 404 for every client route, which looked like an app bug. The harness
  now refuses such paths, as documented in the README.

## 7. Reproduction and pending work

`experiments/README.md` lists the setup, commands, layout and cost method. Raw run records
(`*.meta.json`, `*.log`, `.arc/model_usage.jsonl`, `*.eval/summary.json`) are kept outside the
repository because they contain generated apps. Credentials live only in an untracked env file.

Pending, blocked on API credit or account access:

* repeats and the contracts-only configuration on all apps;
* prestashop, ctrip and 12306 pairs;
* both competition submissions.
