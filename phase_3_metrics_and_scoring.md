# Phase 3: Metrics & X-Y-Z Scoring Specification

This document defines exactly **what the harness computes from the raw tool outputs** (Phase 1 sources, run by the Phase 2 harness). Everything here is plain arithmetic in code, with no LLM involved. The LLM only receives these numbers and writes text about them.

```
Raw tool outputs ──► Metrics (arithmetic) ──► Scores X / Y / Z (0–100)
 OSM, WorldPop,        Section 2                 Section 3
 Google Places
```

**Where it is built:** in Phase 2, step 2.4 (pipeline core). The reference ranges are calibrated after the first live runs on the test cases (Section 5). The `version` in `scoring.yaml` is recorded as `scoring_version` in every result.

---

## 1. Raw Inputs

| Source | Used from the response |
| :--- | :--- |
| **OSM MCP** | Geocode `boundingbox` `[S, N, W, E]`, centre lat/lng; places per category (offices, schools/colleges, transit stops/stations, hospitals/clinics, parking) |
| **WorldPop** | `total_population` for the bbox polygon; population per 5-year age/sex cohort |
| **Google Places** | Per place: `id`, `rating`, `userRatingCount`, `priceLevel`, `primaryType`, `types`, `businessStatus`, `location` |

---

## 2. Metrics

| Metric | Exact definition | Missing when |
| :--- | :--- | :--- |
| `area_km2` | `(N−S)·111.32 × (E−W)·111.32·cos(mean_lat)` of the **analysis area**: the PIN's bounding box (whole-PIN level, 15 to 100 km²) or the square of side 2 x radius (street level; 16 km² at the 2 km standard, 4 km² at 1 km, 1 km² at 500 m) | geocode failed (fatal) |
| `population` | WorldPop total for the bbox | WorldPop failed |
| `density` | `population / area_km2` | WorldPop failed |
| `target_age_share_pct` | Sum of cohorts inside the target age range ÷ `population` × 100. The target range (e.g. 20–39) is chosen by the LLM in query expansion; **code does the summing**. | WorldPop failed |
| `target_age_share_per_year_pct` | `target_age_share_pct / (max_age − min_age + 1)`. Used in Z instead of the raw share, which grows with the width of the age band the model picks (23 to 55 years in the street-level runs) and so made Z compare band widths, not areas | WorldPop failed |
| `competitors_direct` | Unique `place.id` that are `OPERATIONAL`, located inside the bbox, and found by a *direct* query or whose `primaryType` is in the direct type list | Places failed |
| `competitors_substitute` | Same filter, found only by a *substitute* query, not already counted as direct. **For scoring it is scaled to the standard area:** `count x standard_area_km2 / area_km2` (`standard_area_km2: 16` in `scoring.yaml`), so a 500 m scan and a whole-PIN scan are comparable. The raw count is what is shown. | Places failed |
| `competitors_per_10k` | `competitors_direct / population × 10,000` | Places or WorldPop failed |
| `established_share_pct` | Direct competitors with `rating ≥ 4.3` **and** `userRatingCount ≥ 200`, ÷ `competitors_direct` × 100. `0` if there are no direct competitors. | Places failed |
| `anchor_count[c]` | Number of unique OSM places in category `c` inside the bbox, for `c` in `offices, education, transit, hospitals, parking` | OSM failed (per-category: that category only) |
| `anchor_density[c]` | `anchor_count[c] / anchor_area_km2`, where `anchor_area_km2 = π·r²` of the OSM search circle (radius `anchors.radius_m`, default 1,500 m live; 1,000 m in the recorded sample). *Changed from the bbox area: the OSM tools search a circle, so dividing by the bbox area (100 km² for 600116) would understate density about 30x.* | same |
| `search_cap_hit` | `true` if any Places query returned the 60-result maximum (the count may be undercounted) | n/a |

Rules:
* Dedupe by `place.id` before any count. A place found by both a direct and a substitute query counts as direct.
* Closed (`CLOSED_PERMANENTLY`, `CLOSED_TEMPORARILY`) places are shown in the table but excluded from counts.
* All counts and ratios are stored with the inputs that produced them in `score_inputs`, so every score can be audited.

---

## 3. Scores (0–100)

### 3.1 Normalisation

```
norm(v, lo, hi) = clamp((v − lo) / (hi − lo), 0, 1) × 100
```

`lo` and `hi` are fixed reference values per metric in `config/scoring.yaml`. A score is relative to those references, so they must be calibrated (Section 5).

### 3.2 Formulas

| Score | Meaning | Formula |
| :--- | :--- | :--- |
| **X: Saturation & Friction** (higher = harder to enter) | How crowded and how strong the existing competition is | `0.5·norm(competitors_per_10k) + 0.3·norm(established_share_pct) + 0.2·norm(competitors_substitute)` |
| **Y: Infrastructure & Demand Pull** (higher = more footfall drivers) | How many people-attracting anchors per km² | `Σ_c w_c · norm(anchor_density[c])`, with `Σ w_c = 1` |
| **Z: Demographic Fit** (higher = better fit) | Share of target-age residents and how densely people live | `0.6·norm(target_age_share_per_year_pct) + 0.4·norm(density)` (version 2: the share is divided by the age band's width in years so wide and narrow bands compare) |

The weights `w_c` for Y come from query expansion (the LLM proposes them for the business type, e.g. coffee: offices 0.35, education 0.25, transit 0.25, parking 0.10, hospitals 0.05). Code clamps them to `[0, 1]` and renormalises so they sum to 1, and falls back to the defaults in `scoring.yaml` if the output is invalid.

### 3.3 Null rules (never guess)

| Failed layer | Effect |
| :--- | :--- |
| WorldPop | `Z = null`; `competitors_per_10k = null`, so `X` is computed from its remaining terms with weights renormalised and flagged `partial` |
| Places | `X = null` |
| OSM | `Y = null`; if only some categories failed, `Y` is computed from the rest (weights renormalised) and flagged `partial` |

---

> The worked example below assumes the standard area (substitute scaling factor 1); `tests/test_scoring.py` checks it without `area_km2`.

## 4. Worked Example (illustrative numbers: Specialty Coffee Shop, 600116; recomputed for scoring version 2)

* bbox `[13.0210, 13.0550, 80.1380, 80.1750]` → 3.79 km × 4.01 km = **15.2 km²** (the example assumes the standard area, so the substitute scaling factor is 1)
* `population` 154,823 → `density` ≈ **10,200 / km²**

**Z.** Target band 15–45 (31 years): `target_age_share_pct` 37.6 → 1.213% per year, range 1.0–2.0 → 21.3. `density` 10,200 on range 1,000–20,000 → 48.4.
`Z = 0.6·21.3 + 0.4·48.4 =` **32.1**

**X.** 14 direct competitors → 0.90 per 10k, range 0–15 → 6.0. Established: 5 of 14 = 35.7%, range 0–40 → 89.2. 22 substitutes, range 0–60 → 36.7.
`X = 0.5·6.0 + 0.3·89.2 + 0.2·36.7 =` **37.1**

**Y.**

| Category | Count | Per km² | Range | Norm | Weight | Contribution |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Offices | 22 | 1.45 | 0–10 | 14.5 | 0.35 | 5.1 |
| Education | 9 | 0.59 | 0–4 | 14.8 | 0.25 | 3.7 |
| Transit | 14 | 0.92 | 0–12 | 7.7 | 0.25 | 1.9 |
| Hospitals | 5 | 0.33 | 0–5 | 6.6 | 0.05 | 0.3 |
| Parking | 11 | 0.72 | 0–3 | 24.0 | 0.10 | 2.4 |
| | | | | | **Y =** | **13.4** |

Reading it: a low-competition, low-footfall, low-fit area (X 37, Y 13, Z 32). The numbers are illustrative; real street-level scans score higher on competition and footfall (see Section 5).

---

## 5. Calibration & Config

`config/scoring.yaml` (version 2, **provisional**; version 1 had PIN-sized starting values):

```yaml
version: 2   # provisional street-level calibration, 2026-12-29
ranges:
  competitors_per_10k:   [0, 15]
  established_share_pct: [0, 40]
  competitors_substitute: [0, 60]          # per standard area (16 km²)
  target_age_share_per_year_pct: [1.0, 2.0] # share in the target band / band width in years
  density:               [1000, 20000]
  anchor_density:        # per km²
    offices:   [0, 10]
    education: [0, 4]
    transit:   [0, 12]
    hospitals: [0, 5]
    parking:   [0, 3]
weights:
  x: { competitors_per_10k: 0.5, established_share_pct: 0.3, competitors_substitute: 0.2 }
  z: { target_age_share_pct: 0.6, density: 0.4 }   # the age term uses the per-year share
  y_default: { offices: 0.25, education: 0.2, transit: 0.25, hospitals: 0.15, parking: 0.15 }
established: { min_rating: 4.3, min_reviews: 200 }
standard_area_km2: 16.0
```

**Calibration done 2026-12-29 (version 2), from six street-level scans at the 2 km standard** (Gym at Jafferkhanpet Chennai and at Bandra West Mumbai; Cake Shop at Porur; Dental Clinic at Koramangala Bengaluru; Juice Shop at Ambattur; raw values below). It is a first pass from a small sample, not a validated model.

| Metric | Observed (street level) | Old range | New range | Why |
| :--- | :--- | :--- | :--- | :--- |
| `competitors_per_10k` | 4.7 to 12.1 | 0 to 3 | 0 to 15 | The old range gave 100 for every area, so X could not tell them apart |
| `established_share_pct` | 0 to 30 | 0 to 60 | 0 to 40 | No area exceeded 30% |
| `competitors_substitute` (per 16 km²) | 7 to 46 | 0 to 40 | 0 to 60 | Top values were clipped |
| target-age share | 34.7% to 74.9% raw; **1.36 to 1.61% per year** | 15 to 45 (raw) | **1.0 to 2.0 per year** | The raw share follows the width of the age band the model chose (23 to 55 years), not the area. Per-year share removes that |
| `density` | 9,500 to 11,100 per km² | 0 to 30,000 | 1,000 to 20,000 | Spreads the observed range |
| anchors per km² | transit 1.9 to 14.8, hospitals 0 to 6.0, education 0 to 3.9, offices 11.5 (one area), parking 0 to 1.2 | 5 / 2 / 4 / 1 / 3 | offices 10, education 4, transit 12, hospitals 5, parking 3 | Old maxima were exceeded several times over |

Result on the six scans: X now spans about 37 to 62 (was 53 to 85), Z is no longer driven by band width. Known weak points: only 3 cities, OSM offices missing in most scans, and the age term barely varies inside a city (regional data), so Z is mostly density. Re-check when more areas (small towns, outer suburbs) have been scanned.

Calibration procedure: run the 3–5 Phase 2 test cases plus a few deliberately different areas (dense metro core, outer suburb, small town). Check that the scores rank them the way you would expect from local knowledge. Adjust `ranges` first (they set the scale), then `weights`. Record each change in the file's git history.

---

## 6. Known Limitations (shown to users as data notes)

* **The bbox is not the PIN boundary.** It is a rectangle that includes neighbouring areas. Population and anchors use the same box, so density is self-consistent, but the numbers describe the box.
* **Places returns at most 60 results per query.** When `search_cap_hit` is true, competitor counts may be undercounted and X may be understated.
* **OSM coverage varies by city.** A low Y can partly reflect mapping gaps.
* **Z uses only age and density.** The three sources contain no income or spending data, so affordability is not captured.
* **Scores are relative to the reference ranges**, not an absolute judgement of the market.

---

## 7. Tests

* Unit tests per metric and per score using fixed inputs (the Section 4 example is the first test; expected X 43.9, Y 27.4, Z 58.8).
* Edge cases: zero competitors, zero population, `lo == hi`, value outside the range (clamp), weights that don't sum to 1, a missing layer (null rules).
* Property check: raising a competitor count never lowers X; raising an anchor count never lowers Y.

---

## 8. Build Status (2026-12-28)

* **Scoring version 2 (2026-12-29):** provisional street-level calibration and the per-year age term (Section 5). The nine saved live runs were rescored from their saved metrics; originals are kept as `result.before_v2.json` in each run folder. Whole-PIN runs now score a low X because their competitor counts are undercounted (the 100 km² box hits the search caps), which is another reason to prefer street level.

> **Street / address level (added 2026-12-29):** a scan can now be run at two levels, chosen by the user: **whole PIN code area** (the old behaviour) or **street / address** (a PIN plus a street, address or landmark, and a radius of 500 m, 1 km, 1.5 km or 2 km; the standard and default is **2 km**). At street level the point is found with Google Places (OSM Nominatim as fallback), checked to lie inside the PIN, and a square of the chosen radius around it is used for **all three sources**. If the place cannot be found inside the PIN, the scan **falls back to the PIN area** and the result says so. Details: Phase 1 Section 4b, Phase 2 Section 13, Phase 3 Sections 2 and 8, Phase 4 Section 14.

* **Street / address level (2026-12-29):** the analysis area can be a square of 500 m to 2 km (standard 2 km) around a resolved street / address, inside the PIN. Competitor counts, population, density and anchors then describe that area, which also makes scores comparable between locations (PIN boxes vary from 15 to 100 km²). The `ranges` in `scoring.yaml` were set for PIN-sized areas and are **still uncalibrated** for street level: recalibrate with street-level runs.
* **Age share is regional (tested 2026-12-29):** WorldPop returned an identical age split for 500 m, 1 km and 2 km boxes and for an area 10 km away. Only `density` varies locally, so the 60% age term in Z does not distinguish streets. It is shown in the UI as a regional estimate. Decision (2026-12-29): the weight is kept; the UI labels the age mix as PIN / regional level.

* **Implemented:** `market_scout/pipeline/metrics.py` and `scoring.py`, driven by `config/scoring.yaml` (version 1). `tests/test_scoring.py` has the Section 4 worked example (X 43.9, Y 27.4, Z 58.8) plus edge cases, null rules, monotonicity and weight sanitising; all pass.
* **Null rules are shown as NA** (stored as `null`): a missing score or anchor is never `0`. Y is computed from the available anchor categories with weights renormalised and flagged `partial` (`xyz_status.y`). X drops the per-10k term when population is missing (`partial`).
* **Zero competitors** gives `X = 0` (a valid result).
* **Not done yet: calibration (Section 5).** The `ranges` are still the starting values. On the live 600116 run, X was 26-27 (66 to 84 competitors in the 100 km² box) and Z 66-71; anchors could not be measured (OSM failed). Tuning needs the other test areas (560034, 400050) and working OSM data.
* **Undercount fix (2026-12-28):** a Places search that returns the 60-result cap is now split into four quarters, recursively up to 2 levels (`places.tile_depth` in `scoring.yaml`), and results are merged by `place.id`. The whole-area substitute and second direct searches run first so the budget (30 requests per scan) cannot starve them. `search_cap_hit` stays true when the budget runs out or a smallest cell is still capped (true for all dense 600083 runs). Gym 600083: about 60 before, 289 direct plus 48 substitutes after.
* **Relevance filter (built):** a place found only by a *direct* query counts as direct only if its type is in `direct_place_types`, or its name/primary type contains a distinctive word from the direct queries (generic words like shop, store, centre are ignored). Otherwise it is dropped and reported in `data_quality.notes`. Measured on saved runs it removes only 2-3% (juice 6 of 276, gym 10 of 292, dental 0), so the earlier fear of heavy padding was overstated. Known cost: a few real competitors with unusual spellings can be dropped (for example a juice bar named only in Tamil).
* **Earlier observed limitation (before the fix):** the bbox for a PIN is about 100 km², and Places searches are capped at 60 results each, so competitor counts there are undercounted. The run flags it (`search_cap_hit`) and says so in `data_quality.notes`.
