# Market Scout: location intelligence built on an agent harness

**Type a business and a PIN code (or a street) and get a scored, evidence-based view of the location:** how crowded the market is, how much footfall the area has, and how well the local people fit the customer, backed by a real competitor table.

> This project is a worked example of **agent harness engineering**. The interesting part is not the map data. It is the harness around the language model: what the model is allowed to do, what code does instead, how every outside call is gated and counted, and how every failure degrades safely.

![Market Scout: sample result](docs/screenshots/01_landing_and_sample.png)

| | |
| :--- | :--- |
| **Live demo** | *Coming with Phase 5 (cloud deployment). Local screenshots are used below.* |
| **Status** | Phases 1 to 4 built and tested (64 tests). Phase 5 (cloud) designed, with the API-limit controls already built locally. |
| **Stack** | Python, asyncio, FastAPI + server-sent events, plain HTML/JS UI, SQLite, MCP (OpenStreetMap), Claude (swappable engine) |
| **Data** | Google Places (New), OpenStreetMap, WorldPop |

---

## Contents
1. [The idea in one minute](#1-the-idea-in-one-minute)
2. [What the harness is, and what it includes](#2-what-the-harness-is-and-what-it-includes)
3. [How the app is built on the harness](#3-how-the-app-is-built-on-the-harness)
4. [Tool calls: what the model can and cannot do](#4-tool-calls-what-the-model-can-and-cannot-do)
5. [The ten harness concepts: what I used and what I deliberately did not](#5-the-ten-harness-concepts-what-i-used-and-what-i-deliberately-did-not)
6. [Guardrails, failure handling and usage limits](#6-guardrails-failure-handling-and-usage-limits)
7. [The product, in screenshots](#7-the-product-in-screenshots)
8. [Engineering notes: problems I found by measuring](#8-engineering-notes-problems-i-found-by-measuring)
9. [Phases and status](#9-phases-and-status)
10. [Phase 5: cloud and cost control](#10-phase-5-cloud-and-cost-control)
11. [Learn the harness in one file](#11-learn-the-harness-in-one-file)
12. [Run it locally](#12-run-it-locally)
13. [Repository map](#13-repository-map)
14. [Honest limitations](#14-honest-limitations)
15. [Credits and data attribution](#15-credits-and-data-attribution)

---

## 1. The idea in one minute

Founders often pick a suburb on gut feeling or a generic AI prompt. Market Scout gives them local evidence instead: enter **a business type** (cake shop, gym, dental clinic) and **a PIN code**, optionally **a street or landmark inside it**, and it returns:

* **Competition level (X):** competitors per 10,000 residents, how many are well reviewed and busy, and substitutes nearby.
* **Footfall and convenience (Y):** offices, schools, hospitals, transit and parking around the point.
* **Customer fit (Z):** how well the local age mix and population density match the customer.
* A **competitor table** (searchable, sortable, exportable to CSV and a PDF field sheet) and a **plain-English summary**.

**The design principle:** a language model is good at writing and bad at arithmetic and facts. So:

> **Code does the numbers. The LLM only writes words. Every outside call passes one gate. Any failure becomes "NA" instead of a crash.**

Everything below follows from that sentence.

---

## 2. What the harness is, and what it includes

The harness is the Python package [`market_scout/`](market_scout/) (about 1,500 lines). It runs one scan as a fixed pipeline and streams typed events. It contains **no UI code**.

```mermaid
flowchart TD
    IN([business type + PIN + optional street]) --> V0[0 Validate input<br/>code, before any paid call]
    V0 --> Q{usage limits<br/>quota / kill switch}
    Q -->|refused| STOP([clear message, nothing spent])
    Q -->|allowed| G1[1 Find the place<br/>PIN geocode, then street lookup<br/>fallback to PIN]
    G1 --> L1[2 LLM expands the business type<br/>validated, retried]
    L1 --> P

    subgraph P[3 Three data layers at the same time, each isolated]
      direction LR
      C[Census<br/>WorldPop] ~~~ O[Anchors<br/>OpenStreetMap MCP] ~~~ GP[Competitors<br/>Google Places]
    end

    P --> M[4 Metrics and X / Y / Z scores<br/>pure code, null rules]
    M --> L2[5 LLM writes the summary<br/>every number checked against the data]
    L2 --> A[6 Assemble + integrity check<br/>no invented competitors]
    A --> OUT([result JSON + run folder + event stream])

    GATE{{THE GATE<br/>allow-list per stage, budgets, events, trace}} -. guards .- P
    GATE -. guards .- G1
```

### Components

| Component | What it does | File |
| :--- | :--- | :--- |
| **Orchestrator** | The fixed stage list, the three isolated parallel layers, fallbacks, final integrity check, event stream | [`pipeline/run.py`](market_scout/pipeline/run.py) |
| **Tool gate** | The single door for every tool call: allow-list per stage, per-scan cost counting, events and trace around each call | [`tools/registry.py`](market_scout/tools/registry.py) |
| **Budgets and counters** | Per-scan caps and counters for all five external services, plus an optional usage ledger | [`budget.py`](market_scout/budget.py), [`usage.py`](market_scout/usage.py) |
| **Guardrails** | Input validation, secret redaction in logs, prompt-injection containment | [`guardrails.py`](market_scout/guardrails.py), [`prompts/`](prompts/) |
| **Output validators** | Plain-Python checks of every model answer, including that **every number it quotes exists in the data it was given** | [`pipeline/validate_output.py`](market_scout/pipeline/validate_output.py) |
| **Scoring (no LLM)** | Metrics, the competitor relevance filter, X / Y / Z formulas with null rules and calibrated ranges | [`pipeline/metrics.py`](market_scout/pipeline/metrics.py), [`pipeline/scoring.py`](market_scout/pipeline/scoring.py), [`config/scoring.yaml`](config/scoring.yaml) |
| **Swappable LLM engine** | One `generate_json` interface; Claude Code locally, Anthropic or Gemini API for the cloud, a deterministic mock for tests | [`engines/`](market_scout/engines/) |
| **Data adapters** | One per source, plus record-and-replay adapters so everything runs offline for $0 | [`adapters/`](market_scout/adapters/) |
| **Run folder and trace** | Every stage saves its output; every tool call, event and failure is logged to `trace.jsonl` | [`runs.py`](market_scout/runs.py), [`trace.py`](market_scout/trace.py) |
| **Prompts as files** | Versioned system prompts (base, expand, summarize, retry) | [`prompts/`](prompts/) |
| **Cache interface** | Defined, empty until Phase 5 | [`cache.py`](market_scout/cache.py) |

---

## 3. How the app is built on the harness

The harness is the product's core. Everything else is a thin client of one function, `run_scan(...)`, which yields events:

```python
from market_scout.pipeline.run import run_scan

async for ev in run_scan("Gym", "600083", area="Jafferkhanpet", level="area"):
    print(ev["stage"], ev["type"], ev["message"])     # stage_started, tool_call, layer_done, warning, question, result, error
```

| Client | What it adds | File |
| :--- | :--- | :--- |
| **Web app** | FastAPI server, server-sent events for live progress, CSV and PDF export, per-IP rate limit, concurrency cap | [`server.py`](server.py), [`local_ui/`](local_ui/), [`export.py`](export.py) |
| **CLI** | The same scan from a terminal; `usage` command for the limits ledger | [`cli.py`](cli.py) |
| **Walkthrough** | A teaching copy of the whole flow in two files | [`agent_harness/`](agent_harness/) |

Because the UI only reads events, adding a new front end (or the cloud version) does not touch the harness. Because the model sits behind one interface, switching from Claude Code to an API key is a configuration change.

---

## 4. Tool calls: what the model can and cannot do

**The model is given no tools.** In many agents the model chooses tools. Here *code* calls every tool, in a fixed order, so behaviour is predictable and cost is bounded. The model is called at most twice per scan (expand the business type, write the summary) plus bounded retries, and it receives only compact, already-computed data.

Each stage may call only its own tools. Anything else is blocked at the gate:

| Stage | Tool (called by code) | What it fetches | Per-scan cap |
| :--- | :--- | :--- | :--- |
| geocode | `osm.geocode_address` | PIN or suburb to a point and bounding box (OSM MCP, with a direct Nominatim fallback) | 6 (worst case) |
| geocode | `places.geocode_area` | Street, address or landmark to a point inside the PIN (Google Places) | counted with Places |
| census | `worldpop.stats` | Population and age groups for the analysis area (WorldPop API v3) | 4 (worst case) |
| osm | `osm.anchors` | A bundle of five OSM MCP calls: places, schools, parking, offices, transit | 10 (worst case) |
| places | `places.search_text` | Competitors (up to 3 pages of 20, split into quarters when a search hits Google's 60-result cap) | **30 requests total** |
| model | *none* | expand and summarize, as JSON only | **4 calls** |

* **Allow-list at the OSM level too:** only seven of the OpenStreetMap MCP server's tools are on the allow-list. Others it offers (route directions, commute analysis, meeting point, reverse geocode, EV charging) are not, and are listed as blocked.
* **The gate is tested:** a test makes a stage reach for a tool it may not use and checks it is denied and logged.
* **Hooks:** an event fires before and after each call (what the UI shows live), and a trace line is written to `trace.jsonl` (the audit log).

---

## 5. The ten harness concepts: what I used and what I deliberately did not

I built this after working through the ten core ideas of agent harnesses in my learning repo, [Learn-harness-engineering](https://github.com/Sooryavenkat/Learn-harness-engineering). Part of the skill is choosing **not** to use a concept. Market Scout is a fixed workflow, so most "free-roaming agent" machinery would add risk and cost for no gain.

| # | Concept | Used? | How it shows up here |
| :--- | :--- | :--- | :--- |
| 01 | Agent loop | **Partly** | No model-driven loop. The only loop is a **bounded retry**: ask, validate, retry with the exact problem, at most 3 tries |
| 02 | Tool use | **Yes, code-driven** | Every tool call goes through one gate; the model gets none |
| 03 | Permissions and hooks | **Yes** | Per-stage allow-list and budgets are the permissions; events and the trace log are the hooks |
| 04 | Planning and tasks | **No** | The plan is a fixed stage list decided in advance; the model never writes a plan |
| 05 | Context and skills | **Partly** | The model sees only compact data (top 10 competitors, computed scores). No skills, no history compaction |
| 06 | Subagents | **No** | No helper agents. The three data layers are isolated code tasks |
| 07 | Memory persistence | **No** | Nothing is remembered between runs. The run folder is an audit record; the cache is a Phase 5 interface |
| 08 | Background tasks and cron | **Partly** | The three layers run concurrently with `asyncio`. No scheduled jobs |
| 09 | Agent teams and MCP | **Partly** | **MCP** serves OpenStreetMap data. No agent teams |
| 10 | Workflows and goal loops | **Yes** | Code controls the flow; validators decide "done". No goal loop |

---

## 6. Guardrails, failure handling and usage limits

### Never trust the model
* **Numbers are checked.** The summary may only quote numbers present in the data it was given (and their roundings). An invented figure is rejected and the model is told exactly what was wrong (see the walkthrough screenshot in [section 7](#7-the-product-in-screenshots)).
* **No invented competitors.** Before the result is returned, every competitor is checked against the fetched Google data, and its address must be unchanged.
* **Untrusted text is data.** Business names, addresses and the user's text are wrapped in `<untrusted_data>` tags; a test confirms that "ignore previous instructions" inside a business name is inert.
* **The model cannot break the maths.** Its anchor weights are clamped and renormalised by code; garbage falls back to defaults.
* **Secrets are redacted** from every log and event.

### Failure becomes NA, not a crash

| What fails | What the user gets |
| :--- | :--- |
| OpenStreetMap (very common on public servers) | Footfall shows NA with a reason; Competition and Customer fit still computed |
| Google Places | Competition shows NA; the rest still computed |
| WorldPop | Customer fit shows NA |
| The model is down or its answer fails validation | Scores and table still shown; the written summary is replaced by a notice |
| A street lookup cannot be found inside the PIN | The whole PIN area is used and the result says so |
| Zero competitors | A valid result (Competition = 0), not an error |
| Fewer than 2 OSM categories came back | Footfall is NA (never scored from one category) |

### Cost and usage limits
Every outside call is counted at the gate. Per scan: Places 30 requests, model 4 calls, plus caps for OpenStreetMap and WorldPop. A **usage ledger** adds a per-user daily scan quota, global monthly caps per service, a kill switch, and an 80% alert flag; the server adds a per-IP rate limit and a concurrent-scan cap. Refusals happen **before any paid call**. Details and screenshots in [Phase 5](#10-phase-5-cloud-and-cost-control).

---

## 7. The product, in screenshots

All screenshots are local. The cloud version comes with Phase 5.

**Street / address level, a 2 km analysis area, scored with a plain-English reason for the quadrant** (a real scan: Gym near Jafferkhanpet, Chennai):

![Street-level result](docs/screenshots/02_street_level_result.png)

**Ambiguous place names ask the user** (a real suburb scan). The question comes from the harness as an event; the UI just renders it:

![Suburb picker](docs/screenshots/03_suburb_picker.png)

**If the street cannot be found inside the PIN, the harness falls back and says so** (sample-data mode):

![Fallback to the PIN area](docs/screenshots/04_street_level_fallback.png)

**Exports and mobile**

| PDF field sheet (for site visits) | Mobile layout |
| :--- | :--- |
| ![PDF field sheet](docs/screenshots/06_export_pdf_field_sheet.png) | ![Mobile](docs/screenshots/05_mobile.png) |

**Watching the harness work.** The walkthrough prints every step with labels. Here the model "invents" a number and the validator rejects it, then the retry passes:

![Harness walkthrough: the validator rejects an invented number](docs/screenshots/07_harness_walkthrough_validator.png)

---

## 8. Engineering notes: problems I found by measuring

Real findings from running the system against live data. They shaped the design.

| Finding | What I did |
| :--- | :--- |
| **Search caps hide competitors.** Google returns at most 60 places per search; a dense area (gyms near Jafferkhanpet) showed about 60, but the real count was far higher | Capped searches are split into four quarters recursively and merged by place id. Gym at one PIN went from about 60 to 289 competitors. Whole-area cheap searches run first so the budget is never starved |
| **A calibration bug.** The first competition range was 0 to 3 competitors per 10,000 residents; real areas measured 4.7 to 12.1, so every area scored 100 | Recalibrated from six scans across Chennai, Bengaluru and Mumbai. Competition now spreads from about 37 to 62 instead of 53 to 85 |
| **The customer-fit score was measuring the width of the age band**, not the area. The raw target-age share ranged from 35% to 75% only because the model picked bands from 23 to 55 years wide | The score now uses share *per year of age* (a stable 1.4 to 1.6% everywhere). Test-covered |
| **WorldPop's age mix is regional, not local.** Identical for a neighbourhood and an area 10 km away in the same city | Kept the data, **labelled it "PIN / regional level" in the UI** instead of presenting it as street-level |
| **Google returned the postal-code centre as the "street".** `Koramangala, 560034` came back as just `560034` | Search the bare name biased to the PIN's box first, and ignore postal-code results |
| **The OSM MCP geocoder returned nothing for suburb names** (but worked for PINs) | Added a direct Nominatim fallback in the adapter, with a test |
| **I feared Google padded results with irrelevant places.** I measured before building more | A relevance filter built, and it removes only 2 to 3% of results. I kept it, noted its small effect, and did not over-engineer |
| **A browser test caught a UI bug** I introduced: a stray "null" line above live results | Fixed and re-verified in the browser |
| **Street level is cheaper and complete.** A 1 km box returned 20 gyms in one request, uncapped | Street-level scans use about 17 Places requests against 30 for a whole PIN |

---

## 9. Phases and status

The build was planned in five phases, each with a spec document and exit criteria.

| Phase | Document | What it covers | Status |
| :--- | :--- | :--- | :--- |
| 1. Data sources | [`phase_1_data_sources.md`](phase_1_data_sources.md) | Which APIs supply competitors, infrastructure and demographics; exact fields, cost and limits; what was verified live | Done (OSM only partly reliable on public servers, handled as NA) |
| 2. Agent harness | [`phase_2_agent_harness.md`](phase_2_agent_harness.md) | Pipeline stages (code vs LLM), tool allow-list, prompts, events, validation, failure handling, run folder, swappable engine | Built and tested |
| 3. Metrics and scoring | [`phase_3_metrics_and_scoring.md`](phase_3_metrics_and_scoring.md) | Metric definitions, X / Y / Z formulas, null rules, calibration (version 2, provisional) | Built; calibration provisional |
| 4. Local UI and API | [`phase_4_local_ui.md`](phase_4_local_ui.md) | Prompt bar, live progress, chart, summary, table, CSV and PDF export, street level, local FastAPI + SSE server | Built; verified in a real browser |
| 5. Cloud hosting and cache | [`phase_5_cloud_hosting_and_cache.md`](phase_5_cloud_hosting_and_cache.md) | Hosting, Postgres cache, accounts, quotas, spend guards, security, observability | **Designed; API-limit controls built locally; deployment next** |

Overview: [`implementation_phases.md`](implementation_phases.md). Original product idea: [`idea.txt`](idea.txt).

### Tests
**64 tests** (`python -m pytest tests`):
* scoring and the worked example; null rules; calibration regressions
* event order and shape; partial failure of each data layer; zero competitors; cancellation; the ambiguous-place question
* the model failing, returning tampered output, or trying prompt injection
* the tool gate: allow-list, budgets, key redaction, engine contract with stubbed API clients
* street-level resolution: radius, fallback, picker, validation
* usage limits: per-user quota, global caps, kill switch, rate limiter, HTTP 429
* the learning walkthrough must produce the **same scores as the real harness**

---

## 10. Phase 5: cloud and cost control

> **Status:** designed in full; the **API-limit controls are already built and tested locally**. Deployment to the cloud comes next, and a live URL and cloud screenshots will be added here.

Once the app is public I cannot control who uses it, so spend is controlled in layers. The harness already sends every call through one gate, so the limits live in one place.

| Layer | Status |
| :--- | :--- |
| 1. Per-scan caps and counters for all five services | **Built** (always on) |
| 2. Usage ledger: per-user daily quota, global monthly caps, kill switch, 80% alert flag | **Built** (SQLite now; same interface for Postgres) |
| 3. Per-IP rate limit and concurrent-scan cap (HTTP 429) | **Built** |
| 4. Provider-side hard quotas and spend limits | Set at deploy time |
| 5. Sign-in and a small free quota | Phase 5 |
| 6. Result cache (same business and area costs about nothing) | Phase 5 |

What it looks like (local, sample-data mode). The fourth scan in a day is refused **before any paid call**, and rapid-fire requests get a clear rate-limit message:

| Daily quota reached | Rate limit (HTTP 429) |
| :--- | :--- |
| ![Daily limit](docs/screenshots/08_limit_daily_quota.png) | ![Rate limit](docs/screenshots/09_limit_rate_429.png) |

The usage report (`python cli.py usage`) shows each service against its monthly cap and flags alerts at 80%:

![Usage report](docs/screenshots/10_cli_usage_report.png)

**Next for the cloud:** managed Postgres for cache, ledger and run history; sign-in and per-user ids; the rate limiter at the front door; alerts; dashboards and a runbook; hosting for OpenStreetMap lookups. Full plan and exit criteria in [`phase_5_cloud_hosting_and_cache.md`](phase_5_cloud_hosting_and_cache.md) (the limits are in Section 4b).

---

## 11. Learn the harness in one file

[`agent_harness/`](agent_harness/) is a **teaching copy of the whole flow in two files**, in the style of my learning repo: numbered sections, an editable inputs block, labelled narration of every step, and a recorded-data mode that costs $0.

```bash
python -m agent_harness.harness
```

* [`harness.py`](agent_harness/harness.py): inputs, system prompts, the gate, model calls with validators, the data layers, the pipeline. Each of the ten concepts is marked in the code as used or `# NOT USED`.
* [`scoring.py`](agent_harness/scoring.py): the arithmetic, with no LLM.
* [`harness.md`](agent_harness/harness.md): a plain-English explanation and seven experiments (make the model lie, make a data source fail, trigger the gate, switch to street level...).
* [`sample_output.md`](agent_harness/sample_output.md): saved output to compare against.

A test runs it next to the real harness and checks the scores match, so it cannot silently drift.

---

## 12. Run it locally

Python 3.10 or newer (developed and tested on 3.14).

```bash
pip install -r requirements.txt

# 1. See it with no keys and no cost (recorded sample: Cake Shop at PIN 600116)
MOCK=1 python server.py            # open http://127.0.0.1:8000
python -m agent_harness.harness    # the one-file walkthrough
python -m pytest tests             # 64 tests

# 2. Live mode: real Google Places + WorldPop + OpenStreetMap
cp .env.example .env               # add your keys (never commit .env)
python server.py
python cli.py "Gym" 600083 --area "Jafferkhanpet"        # street level (2 km standard radius)
python cli.py "Gym" 600083                               # whole PIN area
```

On Windows PowerShell, set variables with `$env:MOCK="1"` before `python server.py`.

**Live mode needs** a Google Places API key, optionally a WorldPop key, the OpenStreetMap MCP server (a patched copy is in [`tools/osm-mcp-server`](tools/osm-mcp-server); see Phase 1, Section 4a), and either the Claude Code CLI or an Anthropic or Gemini API key for the engine. **Live scans spend real API quota:** read the usage limits first.

| Setting | Purpose |
| :--- | :--- |
| `MOCK=1` | Sample data and a mock model: no keys, no cost |
| `ENGINE=claude_code` / `anthropic` / `gemini` / `mock` | Which model engine to use |
| `MAX_PLACES_REQUESTS`, `MAX_LLM_CALLS`, `RUN_TIMEOUT_S` | Per-scan caps |
| `QUOTAS=1`, `KILL_SWITCH=1`, `USAGE_DB` | Usage ledger, kill switch, ledger file |
| `RATE_PER_MIN`, `MAX_CONCURRENT_SCANS` | Server rate limit and concurrency cap |

---

## 13. Repository map

```
market_scout/            THE HARNESS (no UI code)
  pipeline/              run.py (orchestrator), metrics.py, scoring.py, validate_output.py
  tools/                 registry.py (the gate), fs.py (scoped file access)
  adapters/              places.py, worldpop.py, osm_mcp.py, osm_parse.py, replay.py
  engines/               claude_code.py, anthropic.py, gemini.py, mock.py
  budget.py usage.py guardrails.py events.py trace.py runs.py cache.py config.py prompts.py
prompts/                 base, expand, summarize, retry (versioned)
config/scoring.yaml      reference ranges, weights, limits, quotas (scoring version 2)
server.py cli.py export.py   thin clients of the harness
local_ui/                the web page (no build step)
agent_harness/           the one-file learning walkthrough
fixtures/                recorded sample data, sanitized
tests/                   64 tests
tools/osm-mcp-server/    patched OpenStreetMap MCP server (MIT licence)
phase_1..5_*.md          the spec for each phase
docs/screenshots/        local screenshots used in this README
```

---

## 14. Honest limitations

* **Scoring calibration is provisional.** It rests on six scans in three large cities. It needs small towns and outer suburbs before it should be trusted widely.
* **OpenStreetMap on public servers is unreliable.** It often returns partial data (offices and transit most often), so Footfall is sometimes NA. A paid or self-hosted instance is needed for production.
* **The age mix is regional**, not street-level, and the UI says so.
* **Dense areas can still be undercounted** where even the quarter searches hit Google's cap. The result notes this.
* **Scores are relative to fixed reference ranges.** They are a decision aid, not a forecast.
* **Not yet deployed.** The cloud phase, sign-in and the shared cache are designed, not built.
* **The `anthropic` and `gemini` engines** have been tested only against stubbed clients, not the real APIs.

---

## 15. Credits and data attribution

* **Data:** [Google Places API (New)](https://developers.google.com/maps/documentation/places/web-service); **© OpenStreetMap contributors** (ODbL), via a patched copy of the [open-streetmap-mcp](https://github.com/jagan-shanmugam/open-streetmap-mcp) server (MIT) and Nominatim; [WorldPop](https://www.worldpop.org/) (CC BY 4.0). Please respect each provider's terms before reusing the data.
* **Recorded sample data** in `fixtures/` has personal contact details and reviewer photo metadata removed.
* **Learning foundation:** my own [Learn-harness-engineering](https://github.com/Sooryavenkat/Learn-harness-engineering) course.

---

**Author:** [add your name and links here] &nbsp;|&nbsp; **License:** [add a licence before publishing]
