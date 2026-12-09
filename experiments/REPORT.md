# Closing the requirement-to-test semantic gap in ARC

*Draft. Numbers marked TODO are filled in from `collect.py` output when the runs finish.*

## 1. Problem and hypothesis

ARC compiles a requirement tree into a web application: per leaf node it designs
interfaces, generates its own tests, and iterates TDD until those tests pass. On
arc-bench-lite the hidden tests are Playwright scenarios that locate controls **by
ARIA role, accessible name and containment** (e.g. *the `Undo` button inside the
`Note deleted` status*).

Observation from the baseline pilot on `keep`: every node passed ARC's **own** tests,
yet 5/14 hidden tests failed. Tracing the failures showed the same pattern each
time: the generated UI implemented the behaviour, but not the *interaction
surface* the requirement text described:

* `REQ-2.4` (3 tests): the `Undo` button was rendered next to, not inside, the
  `Note deleted` status; ARC's own tests checked only that both existed.
* A first improved variant (v1) that fed screenshots more aggressively scored 0/14:
  the model copied the *look* of "Take a note" (an input-like box) and built a
  textbox, while the requirement says users *click* it (a button).

**Hypothesis.** The dominant loss is a semantic gap between the requirement text
and ARC's self-generated tests: the interaction contract (roles, accessible names,
containment, states) is implicit in prose, so neither the implementation nor
ARC's tests pin it down. Making that contract explicit before design, and ranking
requirement text above screenshot appearance, should raise hidden pass rate at a
small, bounded cost, without any knowledge of the hidden tests.

## 2. Method (changes to ARC, base `efe522b`)

| # | Change | Files | Targets |
|---|---|---|---|
| 1 | Normalise bench-lite structured descriptions (`{text, image[]}`) into text + an explicit list of visual references, so every stage sees the same requirement | `core/files.py` | pass rate |
| 2 | **Interaction contracts**: one model call per ≤8 leaves extracts `{role, accessible_name, within, states, evidence}` for every control the requirement text mentions; sanitised to valid ARIA roles, cached by requirement revision, attached to leaves that have none. Downstream design/test/TDD prompts already consume `interactions` | `core/interaction_contracts.py`, `core/workflow.py` | pass rate |
| 3 | Visual rule: roles/names/containment come from the requirement text and contracts, never from how a screenshot draws a control | `agents/context/pipeline.py` | pass rate |
| 4 | Visual prefetch: analyse all referenced screenshots concurrently, overlapped with database preparation; raise and adapt `max_tokens` (kimi-k3 returned empty `finish_reason=length` replies at the gateway default) | `core/visual_analysis.py`, `core/workflow.py` | time, stability |
| 5 | Graceful stop on model-transport exhaustion (queue left resumable instead of a traceback); cancel prefetch when DB preparation fails | `core/workflow.py` | stability |
| 6 | Retry gateway transport failures disguised as HTTP 400 (HTTP/2 `PROTOCOL_ERROR`, proxied `connection reset by peer`); the SDK never retries 400s | `agents/model/retries.py`, `agents/model/native_openai.py` | stability |
| 7 | Accept tool-call JSON preceded by leaked reasoning (`...</think>`) or a single code fence, instead of spending a protocol-repair round | `agents/model/tool_sequence.py` | cost, stability |
| 8 | Platform packaging: `submission_config.json` pins model names (the platform injects only base URL / key) | `main.py`, `experiments/build_bundle.sh` | generalisation |

None of the changes reads the hidden tests; the contract extractor sees only the
requirement YAML.

## 3. Experimental setup

* Benchmark: arc-bench-lite `0413e34`, apps `keep`, `stackoverflow`, `bookstack`,
  `prestashop` (TODO: `ctrip`, `12306` if budget allows). Hidden tests run with the
  official Playwright settings (1 worker; 10 s test/expect, 15 s action, 30 s navigation),
  fresh SQLite database per evaluation.
* Model (fixed for both variants): `deepseek-v4-pro` via the arc-bench gateway
  (`chat_completions`); vision `kimi-k3`. `ARC_AGENT_MAX_STEPS=12`, 4 TDD rounds,
  3 protocol repairs (ARC defaults).
* Variants: **baseline** = upstream `efe522b`; **improved** = this branch (commit per run
  recorded in `<run>.meta.json`). Runs of the two variants were launched as
  concurrent pairs on the same machine, so gateway incidents hit both.
* Repeats: TODO per app.
* Metrics: hidden-test pass rate; wall time; model calls; input / cached / output
  tokens; USD cost; crashes and exhausted nodes.

## 4. Results

### 4.1 Pass rate

| App | Baseline runs | Improved runs |
|---|---|---|
| keep (14) | 10, 9 (pilot 9) | 13, 13 |
| bookstack (19) | 3 | 10 |
| stackoverflow (26) | 5 | 7 |
| prestashop (28) | TODO | TODO |
| ctrip (45) | TODO | TODO |

**Ablation (contracts only, `ARC_VISUAL_ANALYSIS=0`, keep):** 12/14 with 6 of 7 nodes
built (`REQ-4.1` cut off by the billing stop below), cost $1.24, i.e. baseline-level
spend. It keeps every `REQ-2.4`/`REQ-2.5` gain, so the pass-rate improvement comes
from the interaction contracts, not from screenshot analysis (which is ~13–28 % of the
full variant's cost and the source of its cost increase).

**Excluded runs:** `keep` r3 (both variants), `prestashop` r1 (both), `ctrip` r1 (both)
were cut off when the gateway key's balance ran out (HTTP 402) at 16:45 UTC on
2026-12-09 (total spend $48.50). The r3 apps were interrupted inside the last node and
score 2/14 (baseline) and 8/14 (improved) because the half-applied edits broke
previously passing features; they measure the interruption, not the variants.

Per-test comparisons (`compare_tests.py`):

* **keep**: the three `REQ-2.4` delete/undo tests fail in every baseline run and pass in
  every improved run (the contract places `Undo`/`Dismiss` *within* the `Note deleted`
  status). Both variants fail `REQ-4.1 Choose a suggested label filter`.
* **bookstack**: improved passes 8 tests the baseline fails (remember-me login, return
  from shelves, item identity, cancel flows, open-from-global-list); baseline passes one
  the improved run fails (`Save a new book`). 8 tests (page/chapter editing, dashboard
  regions) fail in both. The baseline also exhausted TDD on 3 nodes (seeded admin login
  returned 401), the improved run on none.
* **stackoverflow**: 21/26 tests first create an account through a shared helper that
  expects the registered email as an *action* in the banner and then a `Question feed`
  inside a page whose `main` has a single `h1` such as *Home*/*Questions*. The improved
  run fixes the first condition (its contract derived `button "{registered email}"
  within banner` from the requirement text: "Search, Log in and Sign up for anonymous
  visitors, or the registered email for a signed-in account"), which adds `Reject wrong
  password` and `Reject duplicate email`; neither variant renders the `h1`, which the
  requirement text never mentions. This single structural expectation masks most of the
  app's functionality for both variants.

### 4.2 Cost

Prices (USD / 1M tokens), fetched 2026-12-09:

| Model | Input (cache miss) | Cached input | Output | Source |
|---|---|---|---|---|
| deepseek-v4-pro | 1.32 peak / 0.66 off-peak | 0.044 / 0.022 | 3.96 / 1.98 | api-docs.deepseek.com/quick_start/pricing (peak 01–04, 06–10 UTC Mon–Fri) |
| kimi-k3 | 3.00 | 0.30 | 15.00 | **Unverified**: official table at platform.kimi.ai/docs/pricing/chat renders client-side; secondary sources |

`model_usage.jsonl` records provider `prompt_tokens`, which **include** cached
tokens; we bill `(input − cached)` at the miss price and `cached` at the hit price, so
cached tokens are not double counted. Cache-write charges (Kimi) are not modelled.

TODO: table per app (mean ± range) and delta.

### 4.3 Time and stability

TODO. Known events: baseline `keep` r2 crashed after 135 s on a gateway HTTP 400
(`PROTOCOL_ERROR`), the case fixed by change 6; two gateway-wide resets
(12:13, 12:21 UTC) cost every concurrent run one round; baseline `bookstack` r1
exhausted TDD on 3 nodes (seeded-admin login returned 401).

## 5. Online competitions

TODO: submission links, scores, commit SHA and `submission_config.json` for
"ARC-Bench: Web Application" and "ARC-Bench Beta".

## 6. Failure analysis and limitations

* `keep REQ-4.1 "Choose a suggested label filter"` fails for every run of both
  variants; the label chooser is rendered as a group, which the test's helper does not
  accept. Not targeted, to avoid fitting the hidden tests.
* `bookstack`: TODO compare against baseline.
* Cost: the improved variant spends more, mainly on up-front screenshot analysis with
  kimi-k3 (`$15/M` output). Prefetch analyses every referenced image, including those a
  node would never request.
* Few repeats per app (budget- and time-bound); variance estimates are rough.
