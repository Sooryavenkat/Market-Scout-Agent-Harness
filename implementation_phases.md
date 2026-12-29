# Market Scout AI: Phase Index

Enter a business type and a PIN code or suburb, and get a scored view of the location (X-Y-Z scores), a competitor table, a neighborhood summary. Data comes from three sources only: **Google Places (New)**, **OpenStreetMap (MCP)** and **WorldPop**.

Phases 1–4 build the complete product to run **locally**. Phase 5 is only for moving it to the cloud for general public use.

| Phase | Document | What it covers | Depends on |
| :--- | :--- | :--- | :--- |
| **1. Data Sources** | `phase_1_data_sources.md` | Which APIs and tools supply competitors, infrastructure and demographics; exact fields, cost and limits | none |
| **2. Agent Harness** | `phase_2_agent_harness.md` | The Python research engine: pipeline stages (code vs LLM), tool allow-list, system prompts, event stream, validation, failure handling, run folder, CLI, swappable LLM engine (`claude_code` now, API keys later) | 1 |
| **3. Metrics & Scoring** | `phase_3_metrics_and_scoring.md` | Exact metric definitions and the X/Y/Z formulas, null rules, worked example, calibration. Built inside Phase 2 (step 2.4) | 1, 2 |
| **4. Local UI & API** | `phase_4_local_ui.md` | Prompt bar, live progress, X-Y-Z chart, summary cards, competitor table, CSV/PDF export, one closable sample output, local FastAPI + SSE server | 2, 3 |
| **5. Cloud Hosting & Cache** | `phase_5_cloud_hosting_and_cache.md` | Hosting, Postgres cache and database, accounts, quotas and spend guards, security, observability, public-data risks, API-key engines in production | 1–4 complete |

> **Scope change (2026-12-28, after review):** the *Detailed report* feature (LLM-written Markdown/PDF report, `generate_report`, `--report`, `report_ready`, the report button) has been **removed** from the product. The competitor CSV/PDF export stays. Any remaining mention of the report below is historical. Also removed from the results page: the data-quality strip, the `result.json` download, the verdict line and key-driver list. Added: plain-language score names (Competition level, Footfall & convenience, Customer fit), a one-sentence reason per chart quadrant, a reason for the target age band, school/hospital names, and one closable **sample output** (Cake Shop @ 600116) shown on every page load.

> **Street / address level (added 2026-12-29):** a scan can now be run at two levels, chosen by the user: **whole PIN code area** (the old behaviour) or **street / address** (a PIN plus a street, address or landmark, and a radius of 500 m, 1 km, 1.5 km or 2 km; the standard and default is **2 km**). At street level the point is found with Google Places (OSM Nominatim as fallback), checked to lie inside the PIN, and a square of the chosen radius around it is used for **all three sources**. If the place cannot be found inside the PIN, the scan **falls back to the PIN area** and the result says so. Details: Phase 1 Section 4b, Phase 2 Section 13, Phase 3 Sections 2 and 8, Phase 4 Section 14.

## How they fit together

```
Phase 1 data sources ─► Phase 2 harness (+ Phase 3 scoring) ─► Phase 4 local UI ══► LOCAL PRODUCT DONE
                                                                                        │
                                                         (only when going public)       ▼
                                                                               Phase 5 cloud hosting
```

* **Local milestone:** after Phase 4 the product works end to end on your machine. Phase 5 is not needed for that.
* **Clean boundaries:** the harness has no UI code (it exposes events and a Python interface); the UI has no scoring or data logic; cloud concerns (database, auth, quotas, hosting) exist only in Phase 5.
* **Parallel work:** once Phase 2 step 2.8 produces fixtures, Phase 4 steps 4.1–4.4 can be built in mock mode while the rest of Phase 2 is finished.
* **Phase 5 entry gate:** Phases 1–4 pass their exit criteria, scores are calibrated, and real cost per scan has been measured locally.

## Phase test cases

Specialty Coffee Shop / `600116`, Dental Clinic / `560034`, Gym / `400050`, plus one suburb-name input, one invalid PIN and one zero-competitor case.

## Decisions made so far

* Python workflow with fixed stages; the LLM writes text only (query expansion and summary). Code computes all metrics and scores.
* Tools are an allow-list: the three data sources plus scoped filesystem tools. Data tools are called by code; the LLM gets no tools.
* Reviews and complaints are not part of the solution.
* Local LLM is Claude Code; Claude or Gemini API keys are for the cloud, behind the same engine interface.
* Cache and database are deferred to Phase 5; Phase 2 only defines the interface.

## Build status (2026-12-28)

| Phase | Status |
| :--- | :--- |
| 1 Data sources | Done under the fallback plan: Places and WorldPop verified; OSM works only partly (public Overpass limits), so OSM items are NA when they fail (Phase 1, Section 6) |
| 2 Harness | Built and tested (64 tests); live runs verified for Chennai, Bengaluru and Mumbai; scoring calibration is provisional (Phase 3, Section 5) |
| 3 Scoring | Built; worked example passes; calibration open (Phase 3, Section 8) |
| 4 Local UI | Built (detailed report removed; one closable sample output added after review); verified in a real browser on sample data; live-in-browser run not yet (Phase 4, Section 13) |
| 5 Cloud | Not started. API call limits are designed (Phase 5, Section 4b) and the counters, ledger, rate limit and kill switch are already built locally (off by default) |

Street / address level (2026-12-29): built and tested (64 tests; six live street-level scans in Chennai, Bengaluru and Mumbai). Scoring version 2 is a provisional street-level calibration (Phase 3, Section 5).

Quick start: see `README.md`.
