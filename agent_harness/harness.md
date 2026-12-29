# Market Scout Agent Harness: the whole flow in two files

**What this is:** a teaching copy of the harness behind Market Scout, shortened so you can read the entire flow top to bottom.
Use it to explain "this is how the harness I built works".

| File | What it holds |
| :--- | :--- |
| `harness.py` | The flow: inputs, prompts, the gate, LLM calls with checks, the three data layers, the pipeline, and the mock data (last section) |
| `scoring.py` | The arithmetic: metrics, the competitor relevance filter, and the X / Y / Z scores. No LLM in this file |
| `sample_output.md` | Saved terminal output for the default run and five experiments |

Run it from the project root (costs **$0**, no API keys, no network; it uses the recorded Phase 1 data):

```bash
python -m agent_harness.harness
```

---

## 1. The one-line story

> **Code does the numbers. The LLM only writes words. Every outside call passes a gate. Any failure becomes "NA" instead of a crash.**

Market Scout is **not** a free-roaming agent. It is a **fixed pipeline controlled by code**. The model is called at most twice
(expand the business type, write the summary) and never decides what happens next.

```
 0 validate --> 1 find the place --> 2 LLM expands the business --> 3 THREE data layers at once --> 4 metrics + scores
 (code)         (code, fallback)     (LLM + validator)               census | OSM | Google (isolated)  (code only)
                                                                                                          |
                                      6 assemble + integrity check  <--  5 LLM writes the summary  <------+
                                      (code)                             (LLM + number check)
```

## 2. Which of the 10 harness concepts does Market Scout use?

The same ten ideas as in the learning course. Each one is marked in `harness.py` at the point where it would appear, with `# NOT USED` where it doesn't.

| # | Concept | In Market Scout | Where in `harness.py` |
| :--- | :--- | :--- | :--- |
| 01 | Agent loop | **Partly.** No model-driven loop. The only loop is a bounded retry (ask, validate, retry up to 3 times) | Section 5, `ask_llm` |
| 02 | Tool use | **Used, but code calls the tools**, not the model. The model gets no tools | Section 3, `call_tool` |
| 03 | Permissions and hooks | **Used.** Allow-list per stage and budgets are the permissions. Events and the trace log are the hooks | Section 3 |
| 04 | Planning and tasks | **Not used.** The plan is the fixed stage list | `run_scan` header comment |
| 05 | Context and skills | **Partly.** The model gets only compact data (top 10 competitors). Skills and history compaction not used | Stages 2 and 5 |
| 06 | Subagents | **Not used.** The three data layers are isolated code tasks, not agents | Section 6 header |
| 07 | Memory persistence | **Not used.** Nothing is remembered between runs (the cache is an empty stub for the cloud phase) | Stage 6 |
| 08 | Background tasks and cron | **Partly.** The three layers run at the same time (`asyncio.gather`). No cron or schedules | Stage 3 |
| 09 | Agent teams and MCP | **Partly.** MCP is used for OpenStreetMap in the real harness. No agent teams | `anchors_layer` |
| 10 | Workflows and goal loops | **Used.** Code controls the flow and validators decide "done". No goal loop | `run_scan` |

## 3. Section by section

| Section in `harness.py` | What to look for | Full version in the real project |
| :--- | :--- | :--- |
| 1. YOUR INPUTS | The only lines you edit. Business type, location, street-level option, and `SIMULATE` switches for failures | `server.py`, `cli.py` |
| 2. SYSTEM PROMPTS | The rules given to the model. Note what is **missing**: no tools, no plan, no instruction to calculate | `prompts/*.prompt.md` |
| 3. THE GATE | `call_tool` checks permission, runs the tool, logs it. `emit` and `TRACE` are the hooks | `market_scout/tools/registry.py`, `budget.py`, `events.py`, `trace.py` |
| 4. CODE-ONLY RULES | Input validation (before any paid call) and `usable_areas`, which rejects a street lookup that lands outside the PIN | `market_scout/guardrails.py`, `pipeline/run.py` |
| 5. LLM CALLS WITH CHECKS | `ask_llm` retries with the exact problem. `validate_summary` rejects any number the model was not given | `pipeline/validate_output.py`, `engines/` |
| 6. THREE DATA LAYERS | `isolated()` turns any failure into `{"status": "failed"}`. `search_with_tiling` splits a capped Google search into quarters | `adapters/`, `pipeline/run.py` |
| 7. THE PIPELINE | `run_scan`: the stages in order, the fallbacks, and the final check that no competitor was invented | `pipeline/run.py` |
| 8. RUN | Prints the final answer | `cli.py` |
| 9. MOCK SOURCES AND MOCK LLM | Skip unless curious. Recorded data and a fake model | `adapters/replay.py`, `engines/mock.py` |
| `scoring.py` | Metrics, relevance filter, and the X / Y / Z formulas with null rules and the reference ranges | `pipeline/metrics.py`, `pipeline/scoring.py`, `config/scoring.yaml` |

### The three scores (in `scoring.py`)
* **X, competition level** (higher = harder to enter): competitors per 10,000 residents (50%), share that are well reviewed and busy (30%), substitutes scaled to a standard area (20%).
* **Y, footfall and convenience** (higher = better): offices, schools, transit, hospitals and parking per km², weighted by what matters for this business. **NA if fewer than 2 categories came back.**
* **Z, customer fit** (higher = better): share of target-age residents per year of age (60%) and population density (40%). The age data is regional, not street-level.

Each metric is placed on a 0 to 100 scale between two fixed reference values (`RANGES`). A missing input is `None` (NA), never 0.

## 4. How to read it

1. Read the header comment of `harness.py` (the concept table and the section list).
2. Run it and match each printed label to the line of code that printed it:

| Label in the terminal | Printed by |
| :--- | :--- |
| `[YOU SENT]` | The start of `run_scan`: your inputs |
| `[CODE RAN]` | `call_tool`: a tool passed the gate |
| `[GATE BLOCKED]` | `call_tool`: a tool was not allowed |
| `[LLM SAID]` | `ask_llm`: the model's answer |
| `[VALIDATOR]` | `ask_llm`: passed or rejected, with the reason |
| `[OSM]`, `[CENSUS]`, `[PLACES]`, `[SCORING]`, `[RUN]` | `emit`: the event stream a UI would show |

3. Read `scoring.py` once, with the metric table in mind. It is plain arithmetic.

## 5. Experiments (change one thing at a time, section 1 of `harness.py`)

| Try | Edit | What you should see |
| :--- | :--- | :--- |
| A. The model lies | `SIMULATE = {"llm_lies"}` | `[VALIDATOR] ... REJECTED -> these numbers do not appear in the data: 7,777,777`, then a retry that passes |
| B. A data source fails | `SIMULATE = {"osm"}` | `FAILED ... this part will be NA`, and **Y = None**. X and Z are still computed |
| C. Street level | `LEVEL = "area"` | Analysis area becomes about 16 km2 around "Porur Junction" |
| D. Street level that cannot be found | `LEVEL = "area"`, `AREA_TEXT = "Marina Beach"` | `Street level not possible ... using the whole PIN area` |
| E. The gate | `TRY_FORBIDDEN_TOOL = True` | `[GATE BLOCKED] stage 'census' may not call 'places.search_text'` |
| F. The model is down | `SIMULATE = {"llm_down"}` | The scan still finishes, with default search settings and no written summary |
| G. No competitors | `SIMULATE = {"zero"}` | X = 0 (a valid result, not an error) |

Compare with `sample_output.md`.

**Optional 2-minute exercise:** in `scoring.py`, change `MIN_Y_CATEGORIES = 2` to `4` and re-run. The recorded data has only 3 OpenStreetMap categories (education, hospitals, parking), so **Y flips from 33.6 to None (NA)** while X and Z do not change. That is the rule "never score from too little data". Then try `RANGES["competitors_per_10k"]`: with only 4 competitors in the sample, X barely moves (30.2 to 30.8), which shows why the real calibration needed dense areas to expose a bad range.

## 6. What is simplified (be honest when you present it)

* **Mock data only.** Recorded data for a cake shop at PIN 600116. The real harness runs live against Google Places, WorldPop and OpenStreetMap.
* **The OpenStreetMap part** is a recorded file here. The real one talks to an MCP server and has retries and per-category failures.
* **Street-level lookup** uses a tiny built-in table. The real one asks Google Places, falls back to OpenStreetMap, and asks the user to pick when several places match.
* **The model** is a deterministic fake. The real harness uses Claude Code (or an API key) behind the same interface.
* **Search splitting** (`search_with_tiling`) is written out, but the recorded data never hits Google's 60-result cap, so it never runs here.
* **Not copied:** the web server, UI, CSV/PDF export, cancellation, and the live event stream.

## 7. Staying in sync

A test (`tests/test_walkthrough.py`) runs this walkthrough and the real harness on the same recorded data and checks that the scores, competitor counts and population are identical. It also checks the failure experiments. If the real scoring changes and this copy doesn't, that test fails.

```bash
python -m pytest tests/test_walkthrough.py
```
