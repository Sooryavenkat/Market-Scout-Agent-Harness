# Phase 4: Local UI & API (Prompt Experience, Progress, Results, Export)

> **Street / address level (added 2026-12-29):** a scan can now be run at two levels, chosen by the user: **whole PIN code area** (the old behaviour) or **street / address** (a PIN plus a street, address or landmark, and a radius of 500 m, 1 km, 1.5 km or 2 km; the standard and default is **2 km**). At street level the point is found with Google Places (OSM Nominatim as fallback), checked to lie inside the PIN, and a square of the chosen radius around it is used for **all three sources**. If the place cannot be found inside the PIN, the scan **falls back to the PIN area** and the result says so. Details: Phase 1 Section 4b, Phase 2 Section 13, Phase 3 Sections 2 and 8, Phase 4 Section 14.

> **Scope change (2026-12-28, after review):** the *Detailed report* feature (LLM-written Markdown/PDF report, `generate_report`, `--report`, `report_ready`, the report button) has been **removed** from the product. The competitor CSV/PDF export stays. Any remaining mention of the report below is historical. Also removed from the results page: the data-quality strip, the `result.json` download, the verdict line and key-driver list. Added: plain-language score names (Competition level, Footfall & convenience, Customer fit), a one-sentence reason per chart quadrant, a reason for the target age band, school/hospital names, and one closable **sample output** (Cake Shop @ 600116) shown on every page load.


**Goal:** a clean web interface, running locally for now, that lets a founder enter a business type and a location, watch the scan run live, inspect the results, export the competitor list, and download the detailed report. It sits on top of the Phase 2 harness (events, run folder, Python interface) and the Phase 3 scores. The harness has no UI code. This phase has all of it.

Later, when the app is hosted in the cloud, the UI is polished and extended (Section 9). The API and events stay the same.

```
Browser (this phase)  ──HTTP/SSE──►  Local API (FastAPI, 127.0.0.1)  ──►  Harness (Phase 2)
 prompt bar, progress,                POST scan, SSE events,              run_scan(), respond(),
 results, report                      answer, cancel, report, download    cancel(), generate_report()
```

---

## 1. Build Approach

1. **Mock-first (4.1–4.4):** the local server starts in mock mode, replaying recorded fixtures from Phase 2 (`fixtures/*.json` result payloads and recorded event streams) through the same API the live harness will use. No live API cost, and UI work can start as soon as the schema is fixed.
2. **Connect (4.5):** swap the mock replay for the live harness.
3. **Harden (4.6):** edge cases, mobile, polish.

The local page is plain HTML/JS with no build step and no login, bound to `127.0.0.1`. If you later prefer a framework (React, Svelte), only this phase changes.

---

## 2. Prompt Bar & Input Flow

* Structured prompt input:
  * `[ Business Type ]`: free text, with smart suggestions (for example coffee shop, dental clinic, gym, pharmacy).
  * `[ PIN Code / Suburb ]`: location input (6-digit PIN, or suburb name with an optional city).
  * **`[ How precise? ]`**: *Whole PIN code area* (default) or *Street / address (more precise)*. The second choice reveals `[ Street, address or landmark ]` (2-80 characters, must be inside the PIN above) . There is **no radius control**: the analysis radius is the fixed **2 km standard** and the text says places are measured within 500 m to 2 km of the entered place.
* Validation with the same rules as the harness's stage 0 (business type 1–60 characters, allowed characters; PIN format), with inline error messages before anything is sent.
* A clean **`[ Run Market Scout Audit → ]`** trigger, disabled while a run is in progress.
* Suburb picker: if the harness raises a `question` event (ambiguous location), show the options and send the answer back.
* **Cancel** button while a run is active.

---

## 3. Live Progress Feed

A staged progress indicator driven by harness events, not by timers:

1. **Census & Demographics:** loading population and age data
2. **OSM Anchors:** mapping transit, offices, schools, hospitals, parking
3. **Google Maps Competitors:** fetching competitors
4. **Scoring & Summary:** X-Y-Z scores, competitor table, neighborhood summary

Behaviour:
* Each stage shows pending, running, done, partial or failed, from `stage_started` and `layer_done` events (`data.status = ok | partial | failed`).
* Stages 1–3 run in parallel, so they show as running at the same time.
* `warning` events appear under the relevant stage (for example "Census data unavailable for this area").
* Optional expandable activity log from `tool_call` / `tool_result` events (names and counts only).

---

## 4. Output Components

### 4.1 X-Y-Z Visual Diagram
Interactive scatter/bubble chart:
* **X axis:** Competitive Saturation & Friction (higher = harder to enter)
* **Y axis:** Infrastructure & Demand Pull
* **Bubble size and color:** Z, Demographic Fit
* Hover tooltips show the score, a one-line meaning and the key numbers behind it (from `score_inputs`, defined in Phase 3).
* Also shown as three score cards (X, Y, Z) with their numbers, so the result is readable without the chart. A `null` score shows **"NA"** with a short reason (for example "OpenStreetMap data unavailable right now"), never a zero.

### 4.2 Neighborhood Summary
Top summary cards:
* **Population** (and density)
* **Demographics** (target-age share, land-use mix)
* **Infrastructure anchors** (transit, offices, education, hospitals, parking counts)
* The LLM-written narrative.

### 4.3 Competitor Table
Searchable and sortable table with these columns, all from the Phase 1 Places fields:
* Business Name (links to `google_maps_uri`)
* Category
* Street / Address
* Rating & Review count
* Price Tier
* Direct / Substitute badge

(There is no "Top Complaints" column. Reviews and complaints are not part of the solution.)

### 4.4 Sample output
On every page load the results area opens with **one sample result** (Cake Shop at PIN 600116, recorded data) under a highlighted **SAMPLE OUTPUT** banner with a **×** button. Closing it removes the whole sample; a new scan also replaces it. It is served from `fixtures/sample_result.json` as run id `sample` (exports work on it). There is no other sample or history list in the UI.

### 4.5 Score names, quadrant reason and target age
* Scores are shown as **Competition level** (X), **Footfall & convenience** (Y) and **Customer fit** (Z), each with a plain one-line meaning and a one-line how-it-is-calculated note.
* Under the chart, one or two sentences say why the result sits in its quadrant (easier/harder entry, stronger/weaker pull), using the numbers from the result.
* The summary card shows the target age band and a one-line reason (`age_reason` from query expansion), plus school and hospital names from OSM when available.
* Removed from the page: data-quality strip, `result.json` download, verdict line, key-driver list.

### 4.6 Export: Competitor & Neighborhood Table (CSV and PDF)

So a founder can take the list on on-the-ground visits, the results view has an **Export** control with two options.

**What gets exported**
* **Scope choice:** *All competitors* or *Current view* (respects the active search and sort, so a founder can export "only direct competitors, sorted by rating").
* **Competitor columns** (from the Phase 1 Places fields): business name, direct/substitute, category, street address, rating, review count, price tier, business status, Google Maps link, latitude, longitude.
* **Neighborhood block** (PDF; a short header section in CSV is optional): business type, location, "Data as of" date, population, density, target-age share, anchor counts, X/Y/Z scores with their one-line meanings, and the `data_quality` notes (for example the 60-result cap).

**CSV**
* One row per competitor, UTF-8 with a byte-order mark so Excel opens Indian-language names and the ₹ symbol correctly.
* Spreadsheet-injection protection: any cell starting with `=`, `+`, `-` or `@` is prefixed with a single quote, because business names are untrusted text.
* File name like `market-scout_{business}_{location}_{date}.csv`.

**PDF (a field sheet, not the detailed report)**
* A4 landscape. Page 1 has the header (business type, location, date), the three scores and the neighborhood block. The following pages hold the competitor table with the header row repeated on each page.
* Built for visits: sorted as chosen, with a narrow empty **Visited ☐** and **Notes** column at the right, and the Google Maps link on each row.
* Footer on every page: "Data: Google Places, OpenStreetMap contributors, WorldPop. Generated {date}."

**How it works**
* Export is **code only**: it formats the already-validated result JSON. No LLM call and no data-source call, so it is instant, free, and works on any past run reloaded from the local `runs/` folder.
* Served by `GET /api/scan/{run_id}/export` (Section 5). Server-side generation keeps CSV and PDF identical to what the harness returned, and reuses the Markdown/HTML-to-PDF tooling from Phase 2.
* Every figure in the export comes from the result JSON. The UI does not recompute anything.

**States**
* Zero competitors: Export is available for the neighborhood block (PDF) with a "No competitors found" line; CSV is disabled with a tooltip.
* Missing layers: scores and fields that are `null` appear as **"NA"** with a reason, never as `0`.
* A run still in progress: Export is disabled.

### 4.7 Run history (removed from the UI, kept in the backend)
The UI has **no Recent runs list** (removed 2026-12-29). The page shows only the sample output and the scan you run. The harness still saves every run to `runs/<run_id>/` (result, metrics, trace), so history exists on disk for audit and for the CLI (`list_runs()` / `load_run()` in `market_scout/runs.py`). There is no `/api/runs` endpoint.

## 5. Local API (the bridge to the harness)

A small FastAPI app bound to `127.0.0.1` that serves the page and wraps the harness's Python interface (`run_scan`, `respond`, `cancel`, `generate_report`):

| Endpoint | Purpose |
| :--- | :--- |
| `POST /api/scan` | Start a run with `{business_type, location, level: "pin"\|"area", area, radius_m}`; returns `run_id` |
| `GET /api/scan/{run_id}/events` | **Server-Sent Events** stream of the typed events (Phase 2, Section 5) |
| `POST /api/scan/{run_id}/answer` | Answer a `question` event (suburb picker) |
| `POST /api/scan/{run_id}/cancel` | Cancel the run |
| `GET /api/scan/{run_id}/export?format=csv\|pdf&scope=all\|view&q=&sort=` | Generate the competitor/neighborhood export from the result JSON (code only, no LLM or API calls) |
| `GET /api/scan/sample` | The sample output shown on page load |
| `GET /api/scan/{run_id}` | Fetch a finished run's result (reload a past run) |

* One run at a time per browser session is enough for now. Several concurrent runs are possible because each has its own `run_id` and folder.
* Download paths are checked against a fixed whitelist, so no arbitrary file can be read.
* Even on localhost, the API rejects requests whose `Origin` is not the local page, so another website open in your browser cannot start scans (and spend your Places quota).
* Run it with `python server.py` (live harness) or `MOCK=1 python server.py` (fixtures only), then open `http://127.0.0.1:8000`.
* A dev flag (`?mock=1` or `MOCK=1`) replays a recorded event stream instead of calling the harness, which is how the UI is built and demoed with no API cost.

---

## 6. Error & Edge-Case States

| Case | What the UI shows |
| :--- | :--- |
| Invalid or unrecognized PIN / suburb | Inline message from the `error` event; the form stays editable |
| Ambiguous suburb | Picker with the options from the `question` event |
| Zero competitors | Normal result view with an empty-state explanation in the table area, X shown with its note, not a crash |
| Partial tool failure (for example Census missing) | Result still renders; the affected score shows "data unavailable"; the data-quality strip explains it |
| Places search hit the 60-result cap | Note that competitor counts may be undercounted |
| LLM unavailable | Scores and table still show; summary text replaced by a notice |
| Budget or timeout reached | Show what exists, with the note from `data_quality` |
| Connection lost during a run | "Connection lost" state with a Retry that reloads the run by `run_id` |
| Export with zero competitors or missing layers | See Section 4.6 States |
| Cancelled run | Return to the form with a "Run cancelled" message |

---

## 7. Layout & Responsiveness

* Single page: prompt bar at the top; progress feed while running; results below (cards, chart, table).
* Desktop: chart and summary cards side by side, full-width table.
* Mobile: single column; table becomes horizontally scrollable or stacked cards; the prompt bar stays usable with one hand.
* Accessible basics: labelled inputs, keyboard-operable controls, colors not the only signal (the chart also has the score cards).

---

## 8. Project Layout

```
market_scout/
├── server.py                  # local FastAPI app: API + SSE + static files
├── export.py                  # CSV and PDF generation from the result JSON
├── local_ui/
│   ├── index.html
│   ├── app.js                 # state, SSE client, rendering
│   ├── chart.js               # X-Y-Z bubble chart
│   └── style.css
└── fixtures/                  # from Phase 2: sample results and recorded event streams
```

Chart rendering: a small charting library (for example Chart.js or Plotly) or hand-rolled SVG. No build step required.

---

## 9. Later: Cloud UI (not in this phase)

When the app is hosted for the public, the UI is polished and extended without changing the harness or the API contract. Hosting, accounts and auth, quotas, the cache and database, run history and benchmarking are all in **`phase_5_cloud_hosting_and_cache.md`**. The UI-side changes then are:
* Better visual design and branding, polished interactions.
* Sign-in screens, quota messages ("3 scans left today") and a **Refresh** control that bypasses the cache ("Data as of" is already shown locally).
* Attribution footer (OpenStreetMap, WorldPop).
* A run-history page, and a multi-suburb mode on the chart when benchmarking is added.

---

## 10. Build Order

| Step | Deliverable | Verified by |
| :--- | :--- | :--- |
| **Step 4.1** | `server.py` skeleton (serves the page, mock event replay, result and export endpoints); page skeleton, prompt bar with validation and suggestions | `MOCK=1 python server.py` loads the page; invalid inputs blocked inline |
| **Step 4.2** | Progress feed driven by a replayed fixture event stream | All four stages tick in the right order, including partial and failed states |
| **Step 4.3** | Result view: score cards, X-Y-Z chart with tooltips, summary cards, competitor table (search and sort), data-quality strip, CSV and PDF export | Renders from the 3 fixture results, including zero-competitor and missing-layer fixtures; exports open correctly in Excel and a PDF viewer |
| **Step 4.5** | Connect `server.py` to the live harness (`run_scan`, `respond`, `cancel`, `load_run`) in place of the mock replay | Full live run in the browser on `ENGINE=claude_code` |
| **Step 4.6** | Edge-case states, mobile layout, polish | All rows of Section 6 reproduced and checked on desktop and phone widths |

---

## 11. Phase 4 Exit Criteria

1. **Mock mode:** the complete UI renders cleanly on desktop and mobile from the sample result payloads and recorded event streams, with no harness running.
2. **Live flow from a fresh browser session** (`python server.py`, open `http://127.0.0.1:8000`): enter `Specialty Coffee Shop` + `600116` → watch live progress → inspect a real X-Y-Z chart, score cards, summary and a competitor table with real street addresses. Repeat for `Dental Clinic / 560034` and `Gym / 400050`.
3. **Edge cases behave** as in Section 6: invalid PIN, ambiguous suburb (picker), zero competitors (empty state), partial failure (note plus "data unavailable"), cancel.
4. **Report flow:** *Generate detailed report* shows progress, then working Markdown and PDF downloads.
5. **Export:** from a finished scan, *Export → CSV* downloads a file that opens correctly in Excel (names, ₹ and addresses intact, `=`-prefixed names neutralised), and *Export → PDF* downloads an A4 landscape field sheet with the neighborhood block, a repeating table header, Visited/Notes columns and the data-source footer. *Current view* respects the active search and sort. Both work on a reloaded past run without any API call.
6. **Run history:** runs are saved to `runs/` by the backend; the UI shows no history (see 4.7).
7. The UI contains no scoring, metric or data logic: every number it shows comes from the result JSON.
8. No API key appears in any page, response or log; requests from other origins are rejected.

**Local milestone:** when Phases 1–4 are complete, the product is fully usable on your machine, end to end. Nothing in Phase 5 is needed for that.

---

## 12. Assumptions

| # | Assumption | Alternative |
| :--- | :--- | :--- |
| 1 | Plain HTML/JS local page for now; the cloud UI may use a framework | Use React/Svelte from the start |
| 2 | Local only: bound to `127.0.0.1`, no auth | Add auth when hosting |
| 3 | The competitor table has no reviews or complaints column | Add later if a review source is added |
| 4 | The X-Y-Z bubble chart is in this phase | Use three score cards only until the cloud UI |
| 5 | The local API lives in this phase, not in the harness | Keep a minimal server in Phase 2 |
| 6 | Export is generated server-side from the result JSON; the PDF is a visit "field sheet", separate from the LLM detailed report | Generate CSV in the browser; or use the browser's print dialog for PDF |

---

## 13. Build Status and Deviations (2026-12-28)

**Built:** `server.py` (all endpoints in Section 5, SSE with resume, Origin and Host checks, whitelisted downloads), `export.py` (CSV with BOM and formula guard; A4-landscape PDF field sheet with the ₹ glyph, repeating header, Visited and Notes columns and source footer), `local_ui/` (`index.html`, `app.js`, `chart.js`, `style.css`; no build step; all untrusted text is inserted with `textContent`).

**How to run:** `MOCK=1 python server.py` (sample data, no cost) or `python server.py` (live), then open `http://127.0.0.1:8000`.

**Deviation:** `MOCK=1` does not replay a recorded event stream. It runs the real pipeline over the Phase 1 fixtures with the `mock` engine, so the UI exercises the same code path as live runs. Recorded streams and results are also saved in `fixtures/events/` and `fixtures/results/`. The UI's **Test scenarios** menu (sample mode only) simulates a failed census, OSM or Places layer, zero competitors, an unavailable language model, and an ambiguous suburb (demo picker; both options map to the sample data).

**Verified in a real browser** (Edge via Playwright, desktop 1280 px and mobile 390 px): inline validation; the four stages ticking, including partial (OSM) state; score cards, bubble chart with tooltip, summary cards, data-quality strip with "Data as of"; table search and sort; CSV and PDF export downloads (field sheet inspected visually; CSV formula guard unit-checked); report generation with Markdown and PDF links; each failure scenario (X, Y or Z shows **NA** with a reason; the empty table shows a different message for "no competitors" and "Places failed"); suburb picker; cancel; no horizontal scroll on mobile; no console errors. Bugs found and fixed this way: `[hidden]` overridden by `display: grid` (export popover stuck open), grid column overflow on mobile, wrong empty-state text when Places failed.

**Verified 2026-12-29 (Edge via Playwright against the live server):** the sample card with its close button and no history list; an invalid PIN rejected inline (and rejected by the backend before any paid call); a **live suburb-name scan** (`Porur, Chennai`) including the **which-place picker** (2 options) and the result in about 20 s; table search and sort; **CSV export of the current view** (BOM present, 18 rows parse cleanly with 11 columns, formula guard in place); PDF export (valid file, subtitle shows the analysis area); no console errors; no horizontal scroll at 390 px. A bug found this way and fixed: a stray `null` line above live results (an empty sample banner was passed to `replaceChildren`).

**Not verified:** opening the CSV in Microsoft Excel itself (not available here; BOM, quoting and the formula guard were checked with a standard CSV parser); the picker with several **street** matches in the live app (no ambiguous street name was found; it is the same question card as the suburb picker and is unit-tested); the `anthropic` and `gemini` engines against the real APIs.

## 14. Street / Address Level in the UI (added 2026-12-29)

* **Input:** the *How precise?* choice and street / address field described in Section 2 (no radius list; the API still accepts `radius_m`, default 2000). Inline validation: a street-level scan needs a street / address.
* **Result header, "Analysis area":** either "2 km radius around <place> (about 16 km²)" with "Inside PIN 600083", or "whole PIN 600083 area (about N km²)". When the scan fell back to the PIN, a highlighted note says street / address level was not possible, gives the reason, and says the whole PIN area was used.
* **Picker:** if several places match, the existing question card is used, with a last option "None of these: use the whole PIN area".
* **Age label:** the summary card says the age mix is estimated at **PIN / regional level**, not street-level (WorldPop does not provide street-level age data). Decision (2026-12-29): the age weight in Z is kept unchanged; the age part is always PIN / regional level and the UI says so.
* **Exports:** the PDF subtitle shows the analysis area.
* **Sample output:** still a whole-PIN result (Cake Shop @ 600116).
