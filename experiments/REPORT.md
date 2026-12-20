# Closing the requirement-to-test semantic gap in ARC

**Interaction contracts and transport hardening for the ARC requirement compiler**

Code: https://github.com/msghik/agentic-requirement-compiler-improved, branch `arc-improved`
(commits per run are in §4; the unmodified baseline is branch `baseline`, commit `efe522b`).
Base versions: ARC `efe522b` (code-philia/agentic-requirement-compiler), arc-bench-lite `0413e34`.
Status of this document: 2026-12-20. Local experiments are complete except `12306`. Web Application: overall
score 9.13 (6 of 8 tasks, cut short when the credit ran out). Beta: Personal Notes task score 66.77 (31 of 41
tests), after fixing the cause of an earlier 0 (§5).

## Summary

Same model, same test settings, four apps with a direct comparison (106 hidden tests):

| | Original ARC | Interaction contracts |
|---|---|---|
| Hidden tests passed (sum of per-app means) | 28.7 / 106 (27 %) | **50 / 106 (47 %)** |
| Model cost, one run per app | $18.75 | $19.55 (+4 %) |
| Wall time, one run per app | 16.6 h | 14.7 h |

More than half of the gain (13 of 21 tests) comes from one app, `prestashop`. On `keep`, the only app with
repeats, the gain is small (10.7 to 12 of 14); the clearer effect there is lower variance. Apart from `keep`,
each figure is one run per variant.

A later round (§4.6) made ARC work with a model that costs about a quarter as much: on `keep`, `deepseek-flash`
reached 13 and 12 of 14 for about $0.58 per run, where the original ARC scored 8 with the same model for $0.55.

## 1. Problem and hypothesis

ARC compiles a requirement tree into a web application. For every leaf it designs
interfaces, generates its **own** tests, and iterates TDD until they pass. arc-bench-lite
scores the result with **hidden** Playwright scenarios that locate controls by ARIA role,
accessible name and containment, e.g. *the `Undo` button inside the `Note deleted` status*.

First observation (`keep`, pilot and first two baseline runs): almost every node passed ARC's own tests, yet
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
| 9 | **Contracts v2** (after the main comparison, §4.5): pages and screens are not containers; a relative description ("two days from today") is not an accessible name. Enforced in the prompt and in the sanitiser | `core/interaction_contracts.py` | pass rate |
| 10 | Platform packaging: `submission_config.json` pins model names, because the platform injects only base URL and key | `main.py`, `experiments/build_bundle.sh` | generalisation |
| 11 | **Native tool-call formats.** Read DeepSeek's own tool markup (DSML) and equivalent JSON envelopes (`name`/`arguments`, several arrays in a row, stray closing tags). Truncated output is still rejected | `agents/model/tool_sequence.py`, `agents/runtime/plain_codegen.py` | pass rate, cost |
| 12 | **Structure audit.** A preloaded hook adds an accessibility check to every Playwright test ARC generates: 21 axe-core 4.14.1 rules plus three of ours (a control inside a control, one name on two nested containers, one record split over two elements). Violations fail the test with the element named. `ARC_STRUCTURE_AUDIT=0` disables it | `app_type_handler/web_audit/`, `app_type_handler/web.py` | pass rate |
| 13 | Prompt rules that match the audit, and: never save view state (current page, open sidebar) on the server | `agents/context/prompts/common.py` | pass rate |

Changes 11–13 came last and are evaluated separately (§4.6). Changes 6–8 were found during the evaluation itself (§4.4) and landed after the first improved runs. Each run's commit is recorded in `<run>.meta.json`.

## 3. Experimental setup

* **Benchmark:** arc-bench-lite `0413e34`: `keep` (14 hidden tests), `bookstack` (19), `stackoverflow` (26),
  `prestashop` (28), `ctrip` (45). `12306` (47) was not completed: a pair would cost about $22, which the
  remaining credit did not allow.
* **Evaluation (`eval_app.py`):** fresh SQLite database; frontend built; backend serves on one port.
  Playwright uses the official settings (1 worker, 10 s test/expect, 15 s action, 30 s navigation).
  Re-scoring the same app gave the same score each time (`stackoverflow` baseline 5/26; `prestashop` baseline
  2/28 and contracts 15/28, the latter two re-scored on a nearly idle machine).
* **Model (fixed):** `deepseek-v4-pro` via the arc-bench gateway (`chat_completions`), ARC defaults:
  12 agent steps, 4 TDD rounds, 3 protocol repairs.
* **Variants:**
    * **baseline** = upstream `efe522b`;
    * **contracts** = all changes with `ARC_VISUAL_ANALYSIS=0` (main configuration). It uses no vision model;
    * **contracts + screenshots** = the same with `kimi-k3` screenshot analysis (first batch, `907c810`).
* **Execution:** one 8-core machine. 2026-12-09: 6–8 runs in parallel. 2026-12-15: at most 5 in parallel,
  started by `run_queue.py` only in DeepSeek's off-peak hours. `prestashop` and `ctrip` ran as concurrent pairs.

## 4. Results

### 4.1 Pass rate (hidden tests)

| App | Baseline | Contracts | Contracts + screenshots |
|---|---|---|---|
| keep (14) | 10, 9, 13 (mean 10.7) | 12, 12, 12 (mean 12)¹ | 13, 13 |
| bookstack (19) | 3 | 5 (v2²: 7) | 10 |
| prestashop (28) | 2 | **15** | not run |
| ctrip (45) | 13 | **18** | not run |
| stackoverflow (26) | 5 | not run | 7 |

¹ The first of these built only 6 of 7 nodes (billing stop, §4.4). A baseline pilot that also stopped at 6 of 7
nodes scored 9 and is not in the mean. ² Re-run after fixing the extractor (§4.5); not used in the summary.

**What changed, per app** (`compare_tests.py`):

* **keep.** The gain is mostly in the delete, undo and Trash tests (`REQ-2.4`, `REQ-2.5`). The baseline gets them
  right in some runs (all of them in its third run, which scored 13) and wrong in others; with contracts they
  passed in all five runs. Contracts-only always fails `Collapse and expand the sidebar`, which the baseline passes.
  In the run inspected, the collapsed labels are hidden with a screen-reader-only style and so still count as visible.
* **prestashop.** 16 of the baseline's 26 failures stop at one shared step: *Products* should open the *Men*
  listing, and its page has no *Men* heading. The contracts run has it, which unlocks the tests behind it. The
  +13 therefore reflects a few root causes, not 13 independent improvements.
* **ctrip.** +9 tests and −4. Contracts gain the login and city-selection tests; the baseline is better on
  disabled calendar dates and logout. Most booking and order tests fail in both: the baseline cannot operate the *Origin* field, and
  the contracts run mislabels calendar days (§4.5).
* **bookstack.** Contracts fix returning from shelves and the two cancel flows, and lose `Save a new book`. Adding
  screenshots reached 10.
* **stackoverflow.** The shared sign-in step needs (a) the registered email as a banner action and (b) a page with
  one `h1`. The contract supplies (a), which adds two tests. The text never states (b), so 19 tests stay
  blocked for both variants.

### 4.2 Cost

**Prices** (USD per 1M tokens), fetched 2026-12-09. Tokens are provider-reported; nothing is estimated:

| Model | Input (cache miss) | Cached input | Output | Source |
|---|---|---|---|---|
| deepseek-v4-pro | 1.32 peak / 0.66 off-peak | 0.044 / 0.022 | 3.96 / 1.98 | api-docs.deepseek.com/quick_start/pricing. Peak is 01–04 and 06–10 UTC, Mon–Fri |
| kimi-k3 | 3.00 | 0.30 | 15.00 | **Unverified.** The official table at platform.kimi.ai/docs/pricing/chat renders client-side (empty when fetched); value taken from secondary sources |

**Calculation.** Provider `prompt_tokens` (`input` below) **include** cached tokens. Cost per call
is `(input − cached)·p_in + cached·p_cached + output·p_out`, with the DeepSeek peak or off-peak
rate chosen from the call's UTC timestamp. Kimi cache-write charges are not modelled. Raw usage is
kept per run in `.arc/model_usage.jsonl`.

| Run | Calls | Input | Cached | Output | Cost |
|---|---|---|---|---|---|
| keep baseline r1 / r2 / r4 | 53 / 52 / 43 | 1.21 / 1.00 / 0.96M | 0.20 / 0.17 / 0.13M | 0.44 / 0.34 / 0.42M | $1.66 / 1.23 / 1.38 |
| keep contracts r1 / r2 / r3 | 48 / 54 / 50 | 0.91 / 1.21 / 0.99M | 0.14 / 0.15 / 0.16M | 0.37 / 0.48 / 0.48M | $1.24 / 1.65 / 1.49 |
| keep + screenshots r1 / r2 | 65 / 62 | 1.30 / 1.11M | 0.17 / 0.15M | 0.51 / 0.44M | $2.48 / 1.79 |
| bookstack baseline | 141 | 4.14M | 0.48M | 0.96M | $4.44 |
| bookstack contracts | 120 | 3.47M | 0.39M | 1.04M | $4.09 |
| bookstack contracts v2 | 121 | 3.13M | 0.40M | 0.90M | $3.59 |
| bookstack + screenshots | 135 | 3.87M | 0.39M | 0.85M | $5.49 |
| prestashop baseline | 114 | 4.60M | 0.37M | 0.89M | $4.55 |
| prestashop contracts | 141 | 5.80M | 0.48M | 1.16M | $5.81 |
| ctrip baseline | 214 | 9.31M | 0.72M | 1.34M | $8.34 |
| ctrip contracts | 189 | 8.98M | 0.63M | 1.35M | $8.19 |
| stackoverflow baseline | 131 | 4.84M | 0.47M | 0.94M | $4.85 |
| stackoverflow + screenshots | 147 | 5.53M | 0.43M | 1.18M | $7.15 |

| Cost change vs baseline | Contracts | Contracts + screenshots |
|---|---|---|
| keep (means) | +3 % | +50 % |
| bookstack | −8 % | +24 % |
| prestashop | +28 % | – |
| ctrip | −2 % | – |
| stackoverflow | – | +47 % |

* **Contracts are cheap.** Extraction itself costs $0.06–0.22 per run, 3–6 % of the total.
* **Screenshots are not.** kimi-k3 adds $0.32–1.52 per run (18–28 % of that variant's cost).
* **Peak pricing.** Some 2026-12-09 runs paid partly peak rates. At off-peak rates throughout, the largest
  change is $0.23 (stackoverflow + screenshots: $6.92), so the comparisons hold.
* **Cost per hidden test passed** (baseline → contracts): keep $0.13 → $0.12, bookstack $1.48 → $0.82,
  prestashop $2.28 → $0.39, ctrip $0.64 → $0.46.
* **Total spend:** about $48.50 up to 2026-12-09, including excluded runs, about $40 on 2026-12-15, and about $14 on
  2026-12-16: $5.70 for the local flash runs and ¥60.76 (about $8.60) for the first competition run.

### 4.3 Time

| App | Baseline | Contracts | Contracts + screenshots |
|---|---|---|---|
| keep | 9820, 6701, 5396 s | 7329, 6193, 6097 s | 9675, 7515 s |
| bookstack | 21476 s | 13504 s (v2: 11326 s) | 16736 s |
| prestashop | 11970 s | 15117 s | – |
| ctrip | 18956 s | 17693 s | – |
| stackoverflow | 20238 s | – | 22580 s |

Elapsed time is wall time of `arc compile`. Only `prestashop` and `ctrip` ran side by side under the same load.
`bookstack` contracts ran on a quieter day than its baseline, so its speed-up is not evidence for the method.
The `keep` baseline alone varies by a factor of 1.8, so we claim no time improvement.

### 4.4 Stability

| Event | Baseline | Contracts (with or without screenshots) |
|---|---|---|
| `keep` score range | 9–13 (n = 3) | 12–12 (n = 3); with screenshots 13–13 (n = 2) |
| Nodes that failed ARC's own tests | 3 (bookstack) | 4: one each in keep r2, prestashop, bookstack, bookstack v2 |
| Crash before the first node | 1 (keep r2, first attempt: HTTP 400 `PROTOCOL_ERROR` after 135 s) | 0 |
| Quota or billing exhaustion | pilot stopped mid-node (429) | v1 traceback (429), fixed by change 5; 402 handled by change 8 |

An early version of the variant (v1, §1) scored 0/14 on `keep` and is excluded from the comparison.
Runs cut off when the key's balance ran out (HTTP 402, 2026-12-09 16:45 UTC) are excluded: `keep` r3,
`prestashop` r1 and `ctrip` r1 of both variants. The `keep` r3 apps score 2/14 (baseline) and 8/14 (improved)
because half-applied edits broke features that had passed, so they measure the interruption. Before change 8,
ARC kept scheduling nodes after the 402 and recorded each as failed (210 failed calls in one run).
All runs on 2026-12-15 finished without a crash or gateway error.

### 4.5 When contracts are wrong

ARC treats a contract as binding, so a wrong one does damage. Two extraction errors explained most failures in
two runs:

| App | Contract extracted | Consequence |
|---|---|---|
| bookstack | `link "Books" within "homepage"` | Navigation appeared on the homepage only; 8 tests on other pages failed. The requirement says it is available "throughout" |
| ctrip | `button "two days from today"` | Calendar days were labelled with relative wording instead of dates; at least 17 tests stopped at the calendar |

Contracts v2 (change 9) forbids both patterns in general terms. On four apps the bad entries disappeared and
correct ones such as `Undo` within `Note deleted` stayed. Re-running bookstack gave 7/19 instead of 5/19, and the
navigation failures were gone. `ctrip` was not re-run (about $8).

**This is not independent evidence.** The errors were found by studying hidden-test failures on the same apps,
so the 7/19 is reported separately and is not in the summary.

### 4.6 A cheaper model (`deepseek-flash`)

The competition score depends on cost (§5), so we tested `deepseek-flash`. Off-peak it costs $0.15 / 0.003 / 0.60
per 1M input / cached / output tokens, double at peak (same source, fetched 2026-12-16). It also reads images, so it
replaces kimi-k3 for screenshots. All runs are `keep` (14 hidden tests):

| Variant | Without screenshots | With screenshots | Cost per run |
|---|---|---|---|
| Original ARC | 8 | – | $0.55 |
| Contracts v2 | 11, 4 | 5 | $0.43–0.51 |
| + structure audit (12) and its prompt rules | 10, 6, 7 | 13 | $0.39–0.53 |
| + native formats (11) and view-state rule (13) | 10 | **13, 12** | $0.46–0.63 |

Tracing the low scores showed three causes, none of them weak code:

* **Rejected replies.** ARC rejected 115 of 370 design, test and TDD replies (25–43 % per run) in the seven
  flash runs made before change 11, mostly because they used DeepSeek's native markup. For `deepseek-v4-pro` the rate was 2–5 % in the three
  runs checked. After three failed attempts ARC abandons the node: the run that scored 6 lost four nodes this way. The
  new parser accepts all but 4 of the 370, and no node was abandoned in the last three runs.
* **Broken structure.** One app declared the sidebar twice; another split each note over two nested elements. Each
  fault failed most of the tests in its run. Run on finished apps, the audit flags both and passes the two `v4-pro`
  apps we checked (12 and 13 of 14).
* **Saved view state.** One app stored the last page on the server, so new visitors started in Trash.

**How far this goes.** It is one app with one to three runs per row, and the original ARC has a single flash run.
The changes were made after studying hidden-test failures on this same app, and two of our three audit rules come
directly from those failures. The competition runs, which use larger test suites, are the better check.

## 5. Online competitions

Both competitions bill the submitter's own key, and an overall score counts every task that was not run as zero.

| Competition, submission | Bundle | Tasks run | Tests passed | Cost | Overall score |
|---|---|---|---|---|---|
| Web Application, 2 | `6d7f8a6`, `deepseek-v4-pro`, no screenshots | `keep` only | 26 / 715 | ¥60.76 | 2.55 |
| Beta, 3 | `f26f35c`, `deepseek-flash` + screenshots | `keep` only | 0 / 41 | ¥22.98 | 0.00 |
| Web Application, 4 | `400868b`, `deepseek-flash` + screenshots | 6 of 8, cut short | 81 / 715 (11.3 %) | ¥95.24 | **9.13** |
| Beta, 5 | `400868b`, `deepseek-flash` + screenshots | `keep` only | **31 / 41 (75.6 %)** | ¥23.09 | **4.89** (31 / 560) |

Task results of Web Application submission 4. Every run stopped after about 85 minutes, when the API credit ran out;
the apps were scored as they stood. Spreadsheet Workspace and Stack Overflow never started.

| Task | Tests | Features | Cost | Task score |
|---|---|---|---|---|
| Personal Notes (`keep`) | 45.5 % (15 / 33) | 37.5 % | ¥11.02 | 40.25 |
| BookStack | 31.4 % | 37.5 % | ¥13.78 | 25.01 |
| Ctrip | 14.5 % | 9.3 % | ¥20.14 | 12.26 |
| PrestaShop | 14.0 % | 10.9 % | ¥17.48 | 10.78 |
| Railway Booking (12306) | 10.6 % | 6.5 % | ¥15.51 | 8.74 |
| GitHub | 6.0 % | 2.1 % | ¥17.32 | 4.04 |

Run links: Beta submission 5 (Personal Notes): https://arc-bench.com/runs/e68f11203590 ·
Web Application submission 4: https://arc-bench.com/runs/4f69a0f4cfe2 (each task has its own run page; the other
task runs are listed under the same submission). Web Application submission 2 was submitted on 2026-12-16 (run link
not recorded).

**How the score works.** The site expects ¥0.40 per passed test. Above that, the pass rate is divided by
(cost / expected)^0.2; below it, by (cost / expected)^0.1, which is a bonus. Submission 2 cost ¥60.76 against ¥10.40,
so 78.8 / 5.84^0.2 = 55.35, which matches the site; it fell in DeepSeek's peak hours, which doubled its price. On
2026-12-16 it ranked 54th of 70 on the `keep` task leaderboard, where the median entry passed 29 of 33 tests. The
task leaderboard keeps the best run per task, so 55.35 remains our `keep` result; submission 4 is our best overall.

**Why Beta scored zero.** The build log shows all 16 leaf nodes passing their own tests and the app starting
normally. Every hidden test then timed out (10.0 s) in its first step, which waits for one visible button named
"Take a note". The Beta reference image draws that control as a text field with the placeholder "Take a note...",
and with screenshots enabled the agent most likely built a field instead of a button (we could not inspect the
app itself). Commit `400868b` adds a general rule, with generic examples: the requirement text decides a control's
role and name, a reference image only its appearance. With this rule, the Beta re-run (submission 5, same
model, same screenshots, run after the organisers added CNY 60) passed 31 of the 41 scored tests (75.6 %, features
93.8 %) in 140 minutes for ¥23.09, a task score of 75.6 / (23.09 / 12.40)^0.2 = 66.77; the first step now takes about
one second. The run page lists 33 of the 41 tests; the two listed failures are both in REQ-2.5 (Trash after reload,
and deleted notes shown separately). Each node runs only its own E2E test,
so a later node can also break an earlier page unnoticed; re-running earlier E2E tests is the natural next fix.

## 6. Limitations

* **Few repeats.** Only `keep` has repeats. Its baseline ranged from 9 to 13, so a difference of a few tests on a
  single run, such as stackoverflow (+2), bookstack (+2) or even ctrip (+5), could be chance. The prestashop
  gap (+13) is much larger than that spread, but is still one run per variant.
* **Shared steps amplify differences.** Many scenarios begin with the same step, so one missing heading can decide
  16 tests. Scores move in jumps and tests are not independent.
* **Screenshots may matter.** The screenshot variant scored higher on keep (13 vs 12) and bookstack (10 vs 5). It was
  not run on prestashop or ctrip, so contracts-only is the cheaper configuration, not the one shown to score best.
* **Unstated or inconsistent requirements.** A single page `h1` (stackoverflow) and the label chooser's structure
  (keep) are not in the text. The audit of change 12 does require a page `h1`, as a standard axe-core rule; it
  was added after we knew of the stackoverflow failure, and stackoverflow was not re-run. The bookstack text uses both "Book list" and "Books list"; the v2 app chose one, and
  its remaining list tests appear to look for the other. We added no rule for the label chooser or the list
  name, since that would mean copying the tests.
* **Coverage.** `12306` has no comparison, stackoverflow has no contracts-only run, and ctrip was not re-run with v2.
* **Unverified price.** The kimi-k3 price comes from secondary sources. It affects only the screenshot variant.

**Debugging notes.** Two evaluation faults looked like app bugs. Express `sendFile` returns 404 under a
dot-directory, so the evaluator refuses such paths. A port already in use made a working app score 0/28 on a
re-score, so the evaluator now moves to the next free port.

## 7. Reproduction

`experiments/README.md` lists the setup, commands, layout and cost method; `run_queue.py` with `jobs_final.json`
and `jobs_v2.json` reproduces the 2026-12-15 runs, and the other `jobs_*.json` files the 2026-12-16 runs. `results.csv` holds tokens, cost, time and score for every run,
including excluded ones. Generated apps and raw logs are kept outside the repository. Credentials live only in
an untracked env file.

| Runs | Commit |
|---|---|
| All baselines | `efe522b` |
| keep, bookstack, stackoverflow + screenshots | `907c810` |
| keep contracts r1 | `b65c4cd` |
| keep contracts r2, r3; prestashop; ctrip | `1c969c8` |
| bookstack contracts | `8ecc86c` (same `src/` as `1c969c8`) |
| bookstack contracts v2; competition bundle 1 | `6d7f8a6` |
| keep flash, contracts v2 | `5322063` (same `src/` as `6d7f8a6`) |
| keep flash + audit | `a21a39b` |
| keep flash, final; competition bundle 2 | `f26f35c` |
| Role/name rule; competition bundle 4 (Web Application 4, Beta 5) | `400868b` |
