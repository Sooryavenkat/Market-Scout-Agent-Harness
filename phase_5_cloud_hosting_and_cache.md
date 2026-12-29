> **Scope change (2026-12-28):** the detailed report was removed from the product, so report caching, report quotas, report storage and the report job below no longer apply.

# Phase 5: Cloud Hosting, Cache & Database (Public Release)

**Do this phase only when you decide to move from local use to hosting for the general public.** Phases 2 (harness), 3 (scoring) and 4 (UI) all work locally without it. Nothing here changes how a scan works. It adds hosting, persistence, caching, accounts, cost protection and operations around the existing pieces.

**Goal:** a public URL where a user can run a scan; repeat queries return in under 2 seconds at about $0 API cost; and spend, abuse and failures are controlled.

```
Browser ──HTTPS──► Frontend (static)  ──►  Backend API (container)  ──►  Harness (Phase 2)
                                             │   SSE events, auth,            │ ENGINE=anthropic | gemini
                                             │   quotas, rate limits          ▼
                                             ▼                          Places · WorldPop · OSM MCP
                                        Postgres (cache, runs, users, usage)
                                        Object storage (run files, reports)
```

---

## 0. Entry Gate (before starting this phase)

Start only when all of these are true:
1. Phases 1–4 are complete and the local exit criteria pass.
2. You have used the local app on real queries and are happy with the scores (calibration done) and the output.
3. You have **measured real cost per scan** from local `trace.jsonl` files: Places requests, LLM tokens and duration per cold scan and per report. These numbers set the quotas, TTLs and spend caps in Sections 3 and 4.
4. You have decided who the users are (Section 12, decisions 2 and 3).

---

## 1. What Changes Between Local and Cloud

| Area | Local (Phases 2–4) | Cloud (Phase 5) |
| :--- | :--- | :--- |
| LLM engine | `ENGINE=claude_code` | `ENGINE=anthropic` or `gemini` with API keys (the engine switch from Phase 2; no pipeline change) |
| Run files | `runs/<run_id>/` on disk | Local scratch folder during the run, then saved to object storage; metadata in Postgres |
| Cache | `NullCache` / `FileCache` | `PostgresCache` implementing the same two-method interface |
| Users | None (`127.0.0.1`) | Accounts or guarded anonymous access, per-user limits |
| Secrets | `.env` file | Platform secret manager |
| UI | Local page | Same API and events, hosted, polished (Phase 4, Section 9) |
| Run history | Runs saved to the `runs/` folder (Phase 4; no history list in the UI) | Per-user history from Postgres |
| Geocoding and OSM data | Public Nominatim / Overpass, light use | Needs a public-use plan (Section 8) |

---

## 2. Hosting Architecture

**Recommended shape (verify current pricing and limits when you choose):**

* **Frontend:** static hosting (for example Vercel, Netlify or Cloudflare Pages).
* **Backend:** the FastAPI app and harness in **one container** on a container platform (for example Google Cloud Run, Fly.io, Railway or Render), in an **India region** (for example Mumbai) to be close to users and to the Indian data.
* **Database and auth:** Supabase (PostgreSQL plus Auth plus Storage), as in your original plan.
* **Not a good fit:** short-timeout serverless functions for the backend. A scan runs 30–90 seconds, streams SSE and starts the OSM MCP server as a subprocess, so it needs a long-lived container with a request timeout of at least a few minutes.

**Backend container notes**
* Python image with the OSM MCP server installed; the harness starts it over stdio as it does locally (restart once on crash).
* Request timeout set above the scan budget (90 s) and the report job.
* Health check endpoint; graceful shutdown that cancels running scans cleanly.
* Start with one container, in-process background tasks for the report job. If load grows, move reports to a queue and worker (Section 10).

**Environments:** `staging` and `prod`, each with its own database, secrets and API keys. CI builds the image, runs the Phase 2 test suite against mocks, and deploys.

---

## 3. Cache & Database

The `Cache` interface from Phase 2 stays as is (`get(key)`, `set(key, value, ttl_s)`). This phase adds the Postgres implementation and the policy.

### 3.1 Cache layers, keys and TTLs

| Layer | Key | Reuse | Suggested TTL |
| :--- | :--- | :--- | :--- |
| Geocode + bbox | `geo:{location_key}` | All business types | 90 days |
| Census (WorldPop) | `census:{location_key}` | All business types | 180 days |
| OSM anchors | `osm:{location_key}` | All business types (all categories are fetched; weights differ per business) | 30 days |
| Query expansion | `expand:{business_norm}:{prompt_version}` | All locations | 90 days |
| Places competitors | `places:{business_norm}:{location_key}` | One business and one location | 7–14 days |
| Final result | `result:{business_norm}:{location_key}:{scoring_version}:{prompt_version}` | Instant repeat | 7–14 days (bounded by the Places TTL) |

* **Per-layer caching is where the saving is.** A second business type in the same PIN reuses geocode, census and anchors, and pays only for Places and the LLM calls.
* **`location_key`:** the resolved PIN when there is one, otherwise a hash of the geocoded bbox. Two suburb names in one PIN then share cache entries.
* **`business_norm`:** lowercase, trimmed, singular form of the business type. Synonyms ("cafe" vs "coffee shop") would miss the cache. If this matters, add a small alias table later, mapping to the `normalized_business_type` the expansion returns.
* **Versions in keys:** `scoring_version` and `prompt_version` (already recorded in every result) make old results stop matching when the scoring formulas or prompts change.
* **Stale data:** the result TTL is the shortest TTL among its inputs. "Data as of" is already shown locally (Phase 4); add **Refresh** (bypasses the cache, counts against the user's quota).

### 3.2 Behavior

* **Cache hit:** the harness replays the stored stages as fast events (flagged `data.cached = true`), so the UI is unchanged, and returns in under 2 seconds with zero API calls.
* **Partial hit:** use cached layers, fetch the rest. Never cache a layer that returned `failed`. A `partial` layer is cached with a short TTL (for example 1 hour) so it is retried soon.
* **Single flight:** if several users request the same uncached key at once, one run executes and the others wait for its result, so the same Places request is not paid for twice.
* **Do not cache** results from runs that were cancelled, over budget or timed out.

### 3.3 Tables (starting design)

| Table | Key columns | Purpose |
| :--- | :--- | :--- |
| `cache_entries` | `key` (pk), `layer`, `value` (jsonb), `created_at`, `expires_at`, `hits` | The cache |
| `runs` | `run_id` (pk), `user_id`, `business_norm`, `location_key`, `status`, `cached`, `scoring_version`, `prompt_version`, `result` (jsonb), `meta` (jsonb), `created_at` | History, reload by `run_id`, analytics |
| `run_files` | `run_id`, `name`, `storage_path`, `size`, `created_at` | Report and result file pointers |
| `usage` | `user_id`, `day`, `scans`, `reports`, `places_requests`, `llm_tokens` | Quotas and cost tracking |
| `users` | Supabase Auth | Accounts |

Indexes on `cache_entries(expires_at)` (cleanup job) and `runs(user_id, created_at)`. A scheduled job deletes expired cache rows. Row-level security so a user can read only their own runs.

### 3.4 Google Places caching: check the terms first

Google's Maps Platform terms limit how long Places content may be stored. **Confirm the current terms before caching Places responses**, because they decide the Places and final-result TTLs above. A safe default is to keep `place_id` long-term and re-fetch place details for display. If the terms forbid caching a field, store only what is allowed and refetch the rest. The 7–14 day TTL here is a placeholder, not a verified allowance.

---

## 4. Accounts, Quotas & Abuse Control

A public app with paid APIs behind it needs spending limits from day one.

| Control | Detail |
| :--- | :--- |
| **Auth** | Supabase Auth (email or Google). Optionally allow a few free scans per IP without sign-up, with bot protection (CAPTCHA). Decide in Section 12. |
| **Per-user quota** | Scans/day and reports/day (for example 5 and 2 on a free tier). Cache hits count lower or free. |
| **Rate limiting** | Per IP and per user on `POST /api/scan` and `/report`. |
| **Global spend guard** | Monthly cap on Places requests and LLM tokens, kept in the database. At 80% alert; at 100% new uncached scans are refused with a clear message, while cache hits still work. This protects the Places free cap (7,000/month in India) and your API bills. |
| **Concurrency cap** | Maximum concurrent scans per instance and per user; extra requests queue or are rejected. |
| **Input validation** | Same stage-0 rules, enforced server-side again. |

---

## 4b. API Call Limits (counters built locally, 2026-12-29)

**Why:** once the app is public you cannot control who uses it, so every outside call needs a limit at several levels. The harness already sends every outside call through one gate (`tools/registry.py` and `budget.py`), so the limits live in one place.

### Every outside call, and how it is limited

| Service | Per-scan cap (config key in `scoring.yaml`) | How it is counted | Provider-side hard limit (set this in the provider's console, no code) |
| :--- | :--- | :--- | :--- |
| Google Places (search and street lookup) | `max_places_requests: 30` | **Exact**, per page, in `adapters/places.py` | Daily and per-minute quota on the Places API; restrict the key to the server's IP and to this API. Budget alerts only warn. A quota actually stops requests |
| Language model | `max_llm_calls: 4` | **Exact**, per call, in `_llm_json` | Monthly spend limit with the provider. Add a max-tokens limit per call when the API engine is switched on |
| WorldPop | `max_worldpop: 4` | Worst case: 2 per lookup | Free API; respect its own limits; an API key raises them |
| OpenStreetMap anchors (Overpass) | `max_osm_overpass: 10` | Worst case: 5 per lookup | Public servers allow light use only. Plan a paid or self-hosted instance |
| OpenStreetMap lookup (MCP plus Nominatim fallback) | `max_osm_geocode: 6` | Worst case: 2 per lookup | Same. Public Nominatim allows about 1 request per second |

All five counters are also returned in each result as `meta.api_calls`.

### The layers

| # | Layer | Status | Where |
| :--- | :--- | :--- | :--- |
| 1 | **Per-scan caps** for all five services, plus the time limits | **Built, always on** | `market_scout/budget.py`, `tools/registry.py` (`SERVICE_COST`) |
| 2 | **Usage ledger:** per-user daily scan quota, global monthly cap per service, kill switch, usage summary with an alert flag at 80% | **Built. Off locally by default** (`quotas.enabled: false`). SQLite file, same interface for Postgres later | `market_scout/usage.py` (`UsageLedger`) |
| 3 | **Per-IP rate limit** (scans per minute) and **maximum concurrent scans**, answered with HTTP 429 and a clear message | **Built.** In memory, per server instance | `server.py`, `usage.py` (`RateLimiter`) |
| 4 | **Provider-side quotas and spend limits** (table above) | **To do at deploy time** (console settings) | Google Cloud and model provider |
| 5 | **Sign-in** and a small free daily quota; bot check for anonymous use | **Phase 5 step 5.4** (decision 2: sign-in required) | auth service |
| 6 | **Result cache** (same business and area reuses the result; cache hits do not count) | **Phase 5 steps 5.2 / 5.3**; `cache.py` is only an interface today | `market_scout/cache.py` |

### How it behaves
* **Refusal happens before any paid call.** At scan start the ledger checks the kill switch, the user's daily scans and every global monthly cap. A refused scan costs nothing and tells the user why ("Daily limit reached (3 scans per day). Please try again tomorrow." / "Scans are temporarily paused." / "This service has reached its monthly capacity.").
* **A cap reached mid-scan degrades, it does not crash.** The affected layer becomes NA (for example Places refused gives X = NA) and the scan finishes with the other layers.
* **Refused calls are never counted.** The ledger reserves calls atomically.
* **Cache hits** (Phase 5) will skip the ledger, so repeated queries are free and still served when a cap is reached.

### Configuration

| Setting | Where | Default | Meaning |
| :--- | :--- | :--- | :--- |
| `quotas.enabled` or env `QUOTAS=1` | `scoring.yaml` | off | Turn the ledger on |
| `quotas.per_user_daily.scans` | `scoring.yaml` | 3 | Scans per user per UTC day |
| `quotas.global_monthly.<service>` | `scoring.yaml` | scans 3,000; Places 20,000; model 8,000; Overpass 20,000; geocode 6,000; WorldPop 6,000 | Monthly caps for the whole app. **Starting values: set them from your real budget** |
| `quotas.warn_at` | `scoring.yaml` | 0.8 | Usage flags an alert at this fraction |
| `quotas.rate_per_minute`, env `RATE_PER_MIN` | `scoring.yaml` | 6 | Scans per IP per minute |
| `quotas.max_concurrent_scans`, env `MAX_CONCURRENT_SCANS` | `scoring.yaml` | 4 | Scans running at once on this server |
| env `KILL_SWITCH=1` | environment | off | Refuse all new scans immediately |
| env `USAGE_DB` | environment | `usage.db` next to `runs/` | Ledger file |
| env `MAX_PLACES_REQUESTS`, `MAX_LLM_CALLS`, `RUN_TIMEOUT_S` | environment | from `limits` | Per-scan overrides |

Read the current usage with `python cli.py usage` (shows each service's monthly use against its cap, flags alerts, and lists today's use per user).

### Worst case, to size the caps
One whole-PIN scan can make up to 30 Places requests, 4 model calls, about 5 Overpass calls, 2 geocode calls and 2 WorldPop requests. A street-level scan used 17 Places requests in testing. Without a cache, 100 users at 3 scans a day is up to 9,000 Places requests a day. Check the Places price on your own billing before setting the monthly Places cap; this document does not assume one.

### To do for the cloud
1. Swap the ledger to Postgres (same four methods: `check_can_start`, `record_scan`, `record`, `summary`) so limits hold across several instances.
2. Replace the IP address with the signed-in user id (`user_id` is already a parameter of `run_scan`).
3. Move the rate limiter to the front door (Cloudflare or similar) or Redis.
4. Send the 80% alert to email or chat, and add an admin-only usage view.
5. Set the provider-side quotas and spend limits (layer 4) before the first public request.
6. Count cache hits and refreshes against the user's quota (Section 3.4).
7. Decide how to host OpenStreetMap lookups (self-hosted or paid) instead of the public servers.

---

## 5. Security & Privacy

* HTTPS only; CORS restricted to the frontend origin; security headers (CSP, etc.).
* API keys only in the secret manager; never sent to the browser; redacted from logs (Phase 2 guardrails still apply).
* Download links are signed and expire (for example 15 minutes); the whitelisted file names from Phase 4 still apply.
* Stored data is limited to the business type, location, results and account email. State this in a short privacy notice, and provide a way to delete a user's runs.
* Prompt-injection protections (untrusted-data tags, output validation) are unchanged.
* Dependency and container image scanning in CI.

---

## 6. Observability & Operations

* Structured logs per run with `run_id`, user, stage timings and cache hit/miss. `trace.jsonl` is stored with the run files.
* Dashboards and alerts: scans per day, p50/p95 latency (cold and cached), cache hit rate, error rate per layer (WorldPop, OSM, Places, engine), Places and LLM spend against the caps.
* Uptime check on the health endpoint; alert on a high failed-scan rate or a layer outage.
* Backups: database point-in-time recovery; object storage versioning not required (runs can be regenerated).
* A runbook: what to do when Places quota is exhausted, WorldPop is down, or the LLM provider has an outage (the harness already degrades gracefully; the UI shows data-quality notes).

---

## 7. Cloud Engine Settings

* `ENGINE=anthropic` (or `gemini`); keys and model names from the secret manager. `claude_code` is not used in the cloud.
* Run the Phase 2 engine-swap check against the chosen production engine, comparing it with the local `claude_code` output: X/Y/Z must be identical and only the prose may differ.
* Set per-run LLM token caps and a per-day global cap (Section 4).
* Pick the model per stage by cost: a small, fast model for query expansion and the summary; a larger model only for the detailed report if quality needs it.

---

## 8. Public-Use Data Risks (decide before launch)

| Source | Issue at public scale | Options |
| :--- | :--- | :--- |
| **Nominatim (public)** | The public service forbids heavy use (about 1 request per second, valid User-Agent, no bulk traffic) | Cache geocodes aggressively (Section 3), or self-host Nominatim, or use a paid geocoder for the geocode step |
| **Overpass (public)** | Shared servers with fair-use limits and timeouts | Cache anchors per location, or self-host Overpass or an OSM extract for India |
| **WorldPop API** | Free, but task-based and rate-limited | Cache census for months (it changes rarely); precompute for popular PINs if needed |
| **Google Places** | Billing beyond the free cap; caching terms (Section 3.4) | Spend guard, cache within the terms, per-user quota |
| **OSM data licence** | ODbL requires attribution | Show "© OpenStreetMap contributors" in the UI and the report |
| **WorldPop licence** | Attribution required (CC BY 4.0) | Credit WorldPop in the UI and the report |

---

## 9. Optional Features That Need the Cache

These were in the original Phase 4 and are worth doing once the cache exists:

* **Suburb benchmarking:** plot the target PIN beside 2–3 neighbouring PINs on the same X-Y-Z chart. Each neighbour is a full scan, so this is only affordable when layers are cached. It adds a "neighbours" call to the harness and a multi-series mode to the chart.
* **Export:** CSV and PDF export of the competitor table is already built in Phase 4 (Section 4.6); in the cloud it only needs signed, expiring download links.
* **Per-user run history:** the local `runs/` folder (Phase 4; no history list in the UI) becomes a database-backed history for each signed-in user, reloadable by `run_id` at no API cost.

---

## 10. Build Order

| Step | Deliverable | Verified by |
| :--- | :--- | :--- |
| **Step 5.1** | Dockerfile, health check, config via env, staging deploy with `ENGINE=anthropic`; live engine check of the API-key engines against the local `claude_code` results | Scan works end to end on a staging URL; X/Y/Z identical to local on the 3 test cases |
| **Step 5.2** | Postgres schema, `PostgresCache`, per-layer keys and TTLs, versioned result keys, cleanup job | Cache unit tests; second scan of the same query returns in under 2 s with 0 API calls |
| **Step 5.3** | Run storage: run files to object storage, `runs` table, signed downloads, reload by `run_id` | Report downloads work after the container restarts |
| **Step 5.4** | Auth, per-user quotas, rate limits, global spend guard and kill switch (**counters, ledger, rate limit and kill switch already built locally: Section 4b; this step connects them to sign-in and the cloud database**) | Quota, limit and cap tests; cap reached → cached hits still work, new scans refused |
| **Step 5.5** | Single-flight, concurrency caps, partial-layer cache rules | Two simultaneous identical requests make one set of API calls |
| **Step 5.6** | Observability: logs, dashboards, alerts, runbook | A forced layer failure raises an alert |
| **Step 5.7** | Public-data plan from Section 8 (geocoder and Overpass decision), attributions | Load test within provider limits |
| **Step 5.8** | Production deploy, domain, HTTPS, backups | Smoke test from a fresh browser on mobile data |
| **Step 5.9** | Optional: benchmarking, history page | Section 9 features work from cache |

---

## 11. Phase 5 Exit Criteria

1. A public HTTPS URL runs the full flow from a fresh browser: prompt → live progress → real X-Y-Z result and competitor table → detailed report download.
2. **Cache:** repeating a scan returns in under 2 seconds with zero Places, WorldPop, OSM and LLM calls; a second business type in the same PIN reuses geocode, census and anchors and only calls Places and the LLM.
3. Changing `scoring_version` or `prompt_version` correctly bypasses old cached results.
4. **Cost protection:** per-user quotas and rate limits work; hitting the global cap refuses new uncached scans but still serves cached ones; an alert fires at 80%.
5. Two simultaneous identical requests cause one set of API calls.
6. Production runs on `ENGINE=anthropic` (or `gemini`) with X/Y/Z matching the local results on the three test cases.
7. No API key reaches the browser, a log or a response; download links expire.
8. Attributions are shown, and the Nominatim, Overpass and Places usage plan has been decided and tested.
9. Dashboards show scans, latency, cache hit rate and spend; a runbook exists.

---

## 12. Open Decisions

| # | Decision | Default I would start with |
| :--- | :--- | :--- |
| 1 | Hosting provider for the backend | A container platform with an India region and long request timeouts (for example Cloud Run in Mumbai) |
| 2 | Who may use it: sign-in required, or a few anonymous scans | Sign-in required, with a small free daily quota |
| 3 | Free vs paid | Free tier with quotas first; add billing later if needed |
| 4 | Production LLM | One of Claude or Gemini via API key, chosen after the engine-swap check on cost and quality |
| 5 | Geocoder and Overpass for public traffic | Cache hard at first; self-host or switch to a paid service if limits are hit |
| 6 | Google Places caching allowance | Verify the current terms before setting TTLs |
