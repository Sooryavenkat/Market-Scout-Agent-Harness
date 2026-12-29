# Phase 1: Data Sources (Evaluation & Selection)

This document evaluates the exact data sources, APIs, and scrapers needed by the **Phase 2 agent harness** across our three data layers:
1. **Commercial & Competitor Layer** (Google Maps / Apify)
2. **Geospatial & Infrastructure Layer** (OpenStreetMap)
3. **Census & Demographic Layer** (WorldPop)

---

## 1. Commercial & Competitor Layer: Google Places API (New)

**Selected Go-To Method:** Official **Google Places API (New)** via `POST https://places.googleapis.com/v1/places:searchText`.

* **Why this fits:** Returns up to **20 places per request** (up to 60 across 3 pages via `nextPageToken`) in **<1 second**, giving us overall rating, review count, street/address, category, price tier, and hours without scraping individual reviews.
* **Free Monthly Cap & Cost:** **1,000 free requests/month globally** (**7,000 free requests/month in India**) under the Enterprise SKU (`rating`, `userRatingCount`, `priceLevel`). Beyond the free cap: ~$35–$40 per 1,000 requests (~$0.035–$0.04 per 20-place scan).
* **Backup Option:** Apify (`compass/crawler-google-places` or `vortex_data/google-maps`) is kept only as a future backup if we ever need `popularTimesHistogram` or `reviewsTags`.

### Recommended `X-Goog-FieldMask`
```text
places.id,places.displayName,places.formattedAddress,places.shortFormattedAddress,places.addressComponents,places.location,places.googleMapsUri,places.primaryType,places.types,places.businessStatus,places.priceLevel,places.priceRange,places.rating,places.userRatingCount,places.regularOpeningHours,places.websiteUri,places.photos,nextPageToken
```

### Exact Data Points & Examples

#### A. Identity & Street Location (Competitor Table & Map)
| Field Name | Type | Example / Values |
| :--- | :--- | :--- |
| `places.id` | `string` | `"ChIJxxxxxxxxxxxxxxxx"` (Unique Place ID for deduplication & caching) |
| `places.displayName` | `object` | `{"text": "Third Wave Coffee", "languageCode": "en"}` |
| `places.formattedAddress` | `string` | `"12, Mount Poonamallee Rd, Porur, Chennai, Tamil Nadu 600116, India"` |
| `places.shortFormattedAddress` | `string` | `"12, Mount Poonamallee Rd, Porur, Chennai"` |
| `places.addressComponents` | `array` | Structured parts (`route` / street name, `sublocality`, `postal_code`, `locality`) |
| `places.location` | `object` | `{"latitude": 13.0382, "longitude": 80.1565}` |
| `places.googleMapsUri` | `string` | `"https://maps.google.com/?cid=..."` (Direct Google Maps link) |
| `places.businessStatus` | `string` | `"OPERATIONAL"`, `"CLOSED_TEMPORARILY"`, or `"CLOSED_PERMANENTLY"` |

#### B. Category & Price Tier (Direct vs. Substitute + Positioning)
| Field Name | Type | Example / Values |
| :--- | :--- | :--- |
| `places.primaryType` | `string` | `"coffee_shop"`, `"cafe"`, `"bakery"`, `"restaurant"` |
| `places.types` | `array[string]` | `["coffee_shop", "cafe", "food", "point_of_interest"]` |
| `places.priceLevel` | `string` (enum) | `"PRICE_LEVEL_INEXPENSIVE"`, `"PRICE_LEVEL_MODERATE"`, `"PRICE_LEVEL_EXPENSIVE"`, `"PRICE_LEVEL_VERY_EXPENSIVE"` |
| `places.priceRange` | `object` | `{"startPrice": {"currencyCode": "INR", "units": "200"}, "endPrice": {"currencyCode": "INR", "units": "400"}}` *(when available)* |

#### C. Rating & Review Summary (Saturation & Quality Benchmarking)
| Field Name | Type | Example / Values |
| :--- | :--- | :--- |
| `places.rating` | `number` | `4.4` (Average star rating from `1.0` to `5.0`) |
| `places.userRatingCount` | `integer` | `842` (Total number of reviews) |

#### D. Operations & Web Presence
| Field Name | Type | Example / Values |
| :--- | :--- | :--- |
| `places.regularOpeningHours` | `object` | Weekly schedule (`periods` and `weekdayDescriptions` like `"Monday: 8:00 AM – 10:30 PM"`) |
| `places.websiteUri` | `string` | `"https://examplecoffee.in"` (Helps distinguish chains/brands from local shops) |

#### E. Listing Images *(Optional — On-Demand Only)*
| Field Name | Type | Example / Values |
| :--- | :--- | :--- |
| `places.photos` | `array` | `[{"name": "places/ChIJ.../photos/AelY_Cx...", "widthPx": 4032, "heightPx": 3024}]` |

* **How to fetch:** Call `GET https://places.googleapis.com/v1/{photo_name}/media?maxWidthPx=800&key=YOUR_API_KEY`.
* **Cost rule:** Each image fetch is a separate **Enterprise SKU** call (`1,000` free/month globally). Only fetch on-demand when a user clicks a listing, never automatically for all 20 rows.

---

## 2. Geospatial & Infrastructure Layer: OpenStreetMap MCP

**Why we need OSM alongside Google Places API:**
Google Places `Text Search` is best for **competitors** (supply), because each search costs quota/money. **OpenStreetMap is $0** and gives us the **surrounding demand & infrastructure ecosystem (our Y-Axis)**—transit hubs, offices, schools, hospitals, parking, and neighborhood character—without spending extra Google API calls.

**Selected Go-To Method:** **`jagan-shanmugam/open-streetmap-mcp`** (`https://github.com/jagan-shanmugam/open-streetmap-mcp`).

* **Relevant Tools Used (7 of 12):** `geocode_address`, `explore_area`, `analyze_neighborhood`, `search_category`, `find_nearby_places`, `find_schools_nearby`, `find_parking_facilities`.
* **Use the locally patched copy** in `tools/osm-mcp-server/` (see Section 4a, "OSM MCP"), not the PyPI package. Start command: `uvx --with "mcp<2" --from <repo>/tools/osm-mcp-server osm-mcp-server`.
* **Parameter names as verified** (they differ from the upstream README): `find_schools_nearby` takes `education_levels` (not `school_type`); `find_nearby_places` takes `categories` and `limit`; `search_category` takes `category` plus `min_latitude`, `min_longitude`, `max_latitude`, `max_longitude`.
* **OSM is best-effort.** Any OSM call can fail or be slow (public Overpass servers rate-limit). Failed items become **NA**, never `0` (see Section 6, Fallback Plan).
* *(Unused tools for MVP: `get_route_directions`, `analyze_commute`, `suggest_meeting_point`, `reverse_geocode`, `find_ev_charging_stations`.)*

### Exact Data Points & Examples (By Tool)

#### A. Geocoding & Suburb Coordinates (`geocode_address`)
Converts the user's PIN code or suburb (`"600116, Porur, Chennai"`) into coordinates and a bounding box for downstream queries.

| Data Point | Type | Example / Values |
| :--- | :--- | :--- |
| `latitude` / `longitude` | `number` | `13.0382`, `80.1565` |
| `display_name` | `string` | `"Porur, Chennai, Tamil Nadu, 600116, India"` |
| `boundingbox` | `array[number]` | `[13.0210, 13.0550, 80.1380, 80.1750]` (S, N, W, E bounds) |

#### B. Neighborhood & Livability Overview (`explore_area`, `analyze_neighborhood`)
Scans the area around `(latitude, longitude, radius)` to summarize overall infrastructure and livability.

| Data Point | Type | Example / Values |
| :--- | :--- | :--- |
| `amenities_summary` | `object / counts` | Counts of nearby groceries, parks, hospitals, restaurants, banks |
| `transit_access` | `array / counts` | Bus stops (`highway=bus_stop`), metro/train stations (`railway=station`) |
| `walkability_signals` | `object` | Proximity & density of daily-need POIs within walking radius |
| `land_use_character` | `string / tags` | Mix of `residential`, `commercial`, `retail`, or `industrial` zones |

#### C. Demand Anchors & Specific Categories (`search_category`, `find_nearby_places`, `find_schools_nearby`)
Queries targeted foot-traffic drivers inside the suburb bounding box (`min_lat, min_lng, max_lat, max_lng`) or radius.

| Tool & Category | Type | Example / Values |
| :--- | :--- | :--- |
| `search_category` (`office`, `amenity`, `shop`) | `array[object]` | List of matching POIs with `name`, `category/tag`, `lat`, `lng` (e.g., IT parks, offices, clinics, malls) |
| `find_nearby_places` (`radius` in meters) | `array[object]` | Nearby POIs with name, type, coordinates, and distance |
| `find_schools_nearby` (`school_type`) | `array[object]` | Schools, colleges, and universities (e.g., `name`, `school_type`, `lat`, `lng`) |

#### D. Parking Infrastructure (`find_parking_facilities`)
Maps vehicle parking options near the target area (critical for sit-down cafes, clinics, gyms, and retail).

| Data Point | Type | Example / Values |
| :--- | :--- | :--- |
| `parking_locations` | `array[object]` | Nearby surface lots, multi-story garages, and street parking with `name`, `lat`, `lng` |
| `parking_type` | `string` | `"surface"`, `"multi-storey"`, `"underground"`, `"street_side"` |
| `fee_details` | `string / boolean` | `"yes"` / `"no"` / fee info (when mapped in OSM) |
| `capacity` | `integer / null` | Estimated parking spaces (when mapped in OSM) |

## 3. Census & Demographic Layer: WorldPop (REST API / MCP)

**Why we need WorldPop alongside Google Places & OSM:**
Official Indian Census (2011) is organized by Municipal Ward (not PIN code) and is ~15 years old. **WorldPop is free** and gives us **modern (2020+) population counts and age/sex brackets (our Z-Axis)** for *any* bounding box or polygon from OpenStreetMap—working out of the box for Chennai, all of India, and globally.

**Selected Go-To Method:** **WorldPop API v3** (`https://api.worldpop.org/v3`; docs at `/v3/llms.txt`, spec at `/v3/openapi.json`). *The earlier v1 `services/stats` endpoint is gone (404).*

* **How it works:** Pass the `boundingbox` from OSM's `geocode_address` as a GeoJSON `Polygon` (coordinates are `[lon, lat]`) to `POST /population` (`{"geojson": <Polygon>, "year": 2025}`) and `POST /agesex` (optional `age_range: [20, 39]`).
* **Synchronous:** no `taskid`, no polling, no `runasync`. Measured ~0.7 s for a 100 km² box. Years 2015–2030. API key goes in the `X-API-Key` header; anonymous use also works (1,000 requests/day).
* **Returned directly:** `total_population`, `area_km2` and `population_density`, so the harness does not need to compute density itself. `/agesex` returns `agesex_pyramid` (20 classes, `female`/`male`) and, with `age_range`, the share directly.
* *(The data-point tables below keep the original field names for readability; the real v3 field names are in Section 4a and `fixtures/raw/worldpop_600116.json`.)*

### Exact Data Points & Examples

#### A. Total Population (`dataset=wpgppop`)
| Field / Parameter | Type | Example / Values |
| :--- | :--- | :--- |
| `status` | `string` | `"finished"` (or `"pending"` when `runasync=true`) |
| `taskid` | `string` | `"ee2e98e9-b9ea-5eb6-9c26-ecb8cb3469a3"` (used to poll `/v1/tasks/{taskid}`) |
| `data.total_population` | `number` | `154823.45` (Estimated total residents inside the GeoJSON polygon) |

#### B. Age & Sex Structure (`dataset=wpgpas`)
Returns the population pyramid inside the same GeoJSON polygon, broken down by **5-year age cohorts** (`0`, `1`, `5`, `10`, `15`, `20`, `25`, `30`, `35`, ... `80+`) and sex (`male` / `female`).

| Data Point | Type | Example / Values |
| :--- | :--- | :--- |
| `age_cohorts` (5-year brackets) | `array / object` | Population counts per bracket (e.g., `20–24`, `25–29`, `30–34`, `35–39`) split by `male` and `female` |

#### C. Derived Metrics (Computed by Our Agent Harness for Z-Axis)
Using `total_population`, `age_cohorts`, and the OSM bounding box area:

| Derived Metric | Type | Example / Values |
| :--- | :--- | :--- |
| `population_density_per_sq_km` | `number` | `12450` (Total population ÷ bounding box area in km²) |
| `target_age_population` | `integer` | `58200` (e.g., residents aged `20–39` for a specialty coffee shop) |
| `target_age_share_pct` | `number` | `37.6` (`%` of suburb population in the target age bracket) |
| `competitors_per_10k_residents` | `number` | `0.9` (Combines Google Places count + WorldPop population) |

*(Optional Future Enrichment: **DataMeet `Chennai/Wards.geojson` + Census 2011 PCA CSV** stored in a database (see Phase 5) if we later want historical household counts and literacy/worker ratios per Chennai ward.)*

---

## 4. Verification Checks & Exit Criteria

The choices above are decisions until they are proven. Before Phase 2 starts, run each source once with the exact setup the plan assumes, using small throwaway scripts (not product code), and save the raw responses under `fixtures/raw/`. They become the starting fixtures for Phase 2.

| Check | What to confirm |
| :--- | :--- |
| **Google Places** | One `places:searchText` call for a coffee shop inside the `600116` bounding box with the planned field mask: the response shape, whether `priceLevel` / `priceRange` are populated for Indian places, and how pagination and the 60-result cap behave |
| **OpenStreetMap MCP** | The server installs and starts; `geocode_address` plus the six anchor tools return what the plan expects for `600116` (bounding box, counts per category) |
| **WorldPop** | One `stats` call with that bounding box as a polygon for population and for age/sex: accepted polygon size, how long the async polling takes, and the response format |

**Phase 1 exit criteria** *(status: criteria 1 and 3 are met for Places and WorldPop; OSM is accepted under the fallback plan in Section 6; criterion 2 is done in Sections 2, 3 and 4a)*
1. Each check above has a saved raw response for `600116`.
2. Anything that did not behave as assumed has been written back into this document (fields, limits, or the choice of tool).
3. The API keys and the OSM MCP server command needed for Phase 2 are known to work.

## 4a. Verification Results (run 2026-12-28, PIN `600116`, query "cake shop")

Scripts: `scripts/check_places.py`, `scripts/check_osm.py`, `scripts/check_worldpop.py`. Raw responses: `fixtures/raw/`.

| Source | Status | Fixture |
| :--- | :--- | :--- |
| Google Places | **Works as planned** | `google_places_600116_cake_shop.json` |
| WorldPop | **Works, but the API in Section 3 is obsolete** (v1 is gone; use v3, see below) | `worldpop_600116.json` |
| OSM MCP | **Partly verified, accepted with a fallback**: runs with a version pin and a patched copy; `geocode_address` and `explore_area` returned real data; the other tools are rate-limited or unreachable on public Overpass servers (see below and Section 6) | `osm_600116.json` (contains failed calls, kept on purpose) |

### Google Places: confirmed
* `textQuery: "cake shop in 600116 Chennai"`, `pageSize: 2`, `regionCode: "IN"`: HTTP 200, with `nextPageToken` on page 1 and page 2 (4 places over 2 pages; the 60-result cap itself was not exercised to save quota).
* `priceLevel` **and** `priceRange` (INR, e.g. 400–1600) are populated for most Indian places; one of four (Cakes and Berrys) had neither, so the harness must treat both as optional.
* `primaryType` is `cake_shop` for most, `bakery` for Theobroma: category matching must use `types`, not `primaryType` alone.
* Results are not limited to PIN 600116 by the text query alone (it only biases the search). Phase 2 should add `locationRestriction` / `locationBias` with the bounding box.

### WorldPop: the plan's endpoint no longer exists
* `https://api.worldpop.org/v1/services/stats` now redirects to a path that returns **404**. The current API is **v3**: `https://api.worldpop.org/v3` (docs: `/v3/llms.txt`, spec: `/v3/openapi.json`).
* v3 is **synchronous**: `POST /population` `{"geojson": <Polygon>, "year": 2025}` and `POST /agesex` (optional `age_range: [20, 39]`). **No `taskid`, no polling, no `runasync`.** Years 2015–2030, not 2000–2020. Coordinates are `[lon, lat]`.
* Measured for the 600116 bounding box (100 km²): `/population` 0.69 s → `total_population` 815,813, `area_km2` 100.06, `population_density` 8,153/km² (density and area are returned, no need to compute them). `/agesex` returns `agesex_pyramid` (20 classes, `female`/`male`) and, with `age_range`, the share directly (ages 20–39: 282,810 of 815,813 = 34.7%).
* Key goes in the `X-API-Key` header (not a query param). It was accepted. Anonymous use also works (1,000 requests/day).
* Also available: an official MCP server at `https://api.worldpop.org/v3/mcp`.
* **Caveat:** the Nominatim box for a PIN code covers ~10 × 10 km, wider than the actual postal area, so counts (and density) are for that box.

### OSM MCP: version pin, local patch, and unreliable public Overpass
Changes made during Phase 1 (all version-sensitive, keep them in sync with `.env`):

| # | Finding | What was done |
| :--- | :--- | :--- |
| 1 | `uvx osm-mcp-server` crashes at start (`No module named 'mcp.server.fastmcp'`): the package needs `mcp<2`, uvx installs 2.x | `.env`: `OSM_MCP_COMMAND=uvx`, `OSM_MCP_ARGS=--with mcp<2 --from <repo>/tools/osm-mcp-server osm-mcp-server` |
| 2 | Upstream hardcodes `https://overpass-api.de/api/interpreter`, which times out from this network (also with a VPN on) | **Local patched copy** of `osm-mcp-server 0.1.1` in `tools/osm-mcp-server/` (source reviewed first: no subprocess, eval, file or env access; only HTTPS calls to Nominatim, Overpass, OSRM, tile hosts). The patch makes the endpoint configurable (`OVERPASS_URL`, default `https://overpass.openstreetmap.fr/api/interpreter`) |
| 3 | Public mirrors rate-limit per IP (HTTP 429). `overpass.kumi.systems` and `overpass.private.coffee` returned 429 after a few calls; `overpass.openstreetmap.fr` allows roughly one query per half minute and was sometimes unreachable | Patch adds `_overpass_post`: retry on 429/504 with backoff (20 s, 40 s, ... up to 6 tries) and a User-Agent header |
| 4 | **Upstream bug:** `find_schools_nearby` builds its filters from plain strings containing `{{bbox}}`, giving invalid Overpass syntax (HTTP 400) | Fixed in the patched copy (`{bbox}`) |
| 5 | `uv`/`uvx` caches path builds and ignores source edits | Bump the `version` in `tools/osm-mcp-server/pyproject.toml` (currently `0.1.1+local4`) after every edit, or `uv cache clean osm-mcp-server` |
| 6 | `geocode_address`: `"600116, Porur, Chennai, India"` returns an empty list; **`"600116 India"` works** (a dict, not a list; `lat`/`lon` strings; `boundingbox` strings `[S, N, W, E]` = 12.9875, 13.0779, 80.1147, 80.2069) | Use `"<PIN> India"` |
| 7 | **False zeros:** when Overpass fails, `analyze_neighborhood` and `explore_area` return all-zero scores/counts with `isError: false`; the failures are hidden in per-category `"error"` keys | Harness must scan results for `error` keys and mark those categories NA (Section 6) |

**Result of the final run:** `geocode_address` and `explore_area` returned real data (police stations, fuel stations, etc. near Porur). `analyze_neighborhood` returned zeros with per-category connection errors; `search_category`, `find_nearby_places`, `find_schools_nearby` and `find_parking_facilities` failed with connection or 429 errors. The raw failures are saved in `fixtures/raw/osm_600116.json` and are useful as test fixtures for the fallback paths.

**Decision:** OSM is treated as *best-effort*. We stopped trying to make the public Overpass servers reliable, because slow retries make a poor user experience. Phase 2 follows the fallback plan in Section 6. Counts per anchor category for `600116` remain **unverified** until a reliable Overpass source exists (Phase 5: cache, or self-hosted Overpass or an India extract).

## 4b. Street / Address Level Findings (tested 2026-12-29, PIN `600083`, area "Jafferkhanpet")

Question: can a PIN plus a street, address or landmark give a more precise analysis area using only the three sources?

| Source | Finding |
| :--- | :--- |
| **Google Places** (resolve the place) | `places:searchText` with `"<area>, <PIN>"` returned the right locality (K. K. Nagar, West Jafferkhanpet, Kodambakkam High Road). It is the primary resolver (1 request). Results are kept only if the point is inside the PIN's bounding box and the address is not tagged with a different PIN. |
| **OSM Nominatim** (resolve the place) | Fine for landmarks and well-known neighbourhoods (Jafferkhanpet gave a 2.2 km box). Ambiguous names returned unrelated places (`KK Nagar` gave a hospital; `Sri Venkateswara Nagar` gave a school 15 km away). Used only as the fallback resolver, with the same inside-the-PIN and not-too-broad checks. |
| **Google Places** (search in the area) | Text Search accepts a **rectangle** `locationRestriction` (circles are only a bias), so the analysis area is a square of side 2 x radius. A 1 km radius (4 km²) returned 20 gyms in one request, uncapped; 500 m returned 6. The whole-PIN gym scan needed 30 requests and stayed capped. |
| **WorldPop** | Accepts small polygons. 500 m (1 km²), 1 km and 2 km boxes all worked in about 1.5 s. **Population and density are local** (11,004 / 12,223 / 11,549 per km² for 500 m / 1 km / 2 km). **The age split is not**: the 15-40 share was identical (41.9%) for every box size and for an area 10 km away, and differed only in another city (Mumbai). The age mix is therefore a regional estimate. Do not present it as street-level data (the UI labels it PIN / regional level). The grid is about 100 m, so 500 m is the smallest sensible radius. |
| **OSM MCP anchors** | Already point-plus-radius, so they only need the new centre and radius. Public Overpass reliability is unchanged. |

Decision: street level is feasible. Standard radius 2 km. Keep the whole-PIN level as a user choice and as the automatic fallback.

## 4c. Update (2026-12-29): what changed for OpenStreetMap in live use
* The MCP `geocode_address` tool worked for PINs but returned nothing for suburb names (`Porur`, `Porur, Chennai`). The adapter now falls back to a direct Nominatim lookup (free, India only, up to 5 candidates, a generic client name is sent).
* Anchors (`explore_area` and friends) are no longer all failing: complete in 2 of 10 live runs, partial in the rest. Offices and transit are missing most often. Y is NA when fewer than 2 categories return.

## 5. Working Agreement: Keys and Server Details

Whenever an API key or MCP server detail is needed (the Google Places key, the command that starts the OSM MCP server, an Anthropic or Gemini key later), **the builder asks you for it at that moment** instead of guessing or stubbing it.

* Keys and server commands go into the local `.env` file, which is git-ignored. They are never written into these documents, source code, fixtures or logs.
* If something is missing or fails (for example Places billing not enabled, or the MCP server not starting), the builder stops and tells you what is needed rather than working around it.

## 6. Fallback Plan: OSM Errors Become NA

Responsiveness matters more than completeness: a scan must never wait minutes on Overpass.

| Rule | Detail |
| :--- | :--- |
| **Time budget** | Each OSM call gets a hard timeout (target 8-10 s, whole OSM stage at most ~30 s, configurable). The patched server's 20 s+ backoff retries are for offline checks; in the harness, the adapter cancels at its own budget. |
| **Per-item failure** | A tool call, or a category inside `explore_area` / `analyze_neighborhood`, that errors, times out, returns 429/400 or contains an `"error"` key is recorded as **`NA`** (stored as `null`), never `0`. |
| **Suspect zeros** | An all-zero result is only trusted as "nothing nearby" if no `error` key is present anywhere in it. Otherwise the whole result is NA. |
| **Partial results** | Categories that succeeded are used; failed ones are NA. Y is computed from the available categories (weights renormalised) and flagged `partial`; if none succeeded, Y = NA. Matches `phase_3_metrics_and_scoring.md` Section 3.3. |
| **Never block** | Places and WorldPop continue regardless. X and Z are shown even when Y is NA. No automatic long retries in the user-facing path. |
| **UI wording** | Missing OSM values show **"NA"** with a short reason ("OpenStreetMap data unavailable right now"), never `0`. Phase 4 cards and tables follow this. |
| **`data_quality`** | The run records `osm: ok / partial / failed` plus the failed items and error text, so the summary text can say what is missing. |
| **Later improvement** | Phase 5: cache anchors per location, or self-host Overpass / an India extract, so NA becomes rare. |
