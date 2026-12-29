# Agent Harness - Sample Output
Saved terminal output from the mock (recorded-data, $0) mode. Compare yours against it.
The per-run folder path and timings differ on your machine. Everything else should match.

## Default run (whole PIN area)

Command:
```bash
python -m agent_harness.harness
```

```text
================================================================
MARKET SCOUT AGENT HARNESS (walkthrough)   MODE: MOCK (recorded data, $0)
================================================================
[RUN] Validating input
[YOU SENT] business type='Cake Shop', location='600116', level='pin'
[OSM] Locating 600116
[CODE RAN] osm.geocode_address  (stage 'geocode' is allowed to)
[OSM] Analysis area: pin (100.67 km2): 600116, Zone 11 Valasaravakkam, Chennai, Chennai Metropolita
[RUN] Planning searches for this business type (LLM)
[LLM SAID] expand (try 1): {"normalized_business_type": "cake shop", "direct_queries": ["cake shop", "bakery"], "substitute_queries": ["dessert shop"], "direct_place_types": ["c...
[VALIDATOR] expand: passed
[CENSUS] Loading population and age data...
[CODE RAN] worldpop.stats  (stage 'census' is allowed to)
[OSM] Mapping transit, offices, schools, hospitals and parking...
[CODE RAN] osm.anchors  (stage 'osm' is allowed to)
[PLACES] Finding competitors on Google Maps...
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[CENSUS] Loading population and age data: ok
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[OSM] Mapping transit, offices, schools, hospitals and parking: partial
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[PLACES] Finding competitors on Google Maps: ok
[SCORING] Computing metrics and scores (code, no model)
[CODE RAN] X=30.2  Y=33.6  Z=59.1   status={'x': 'ok', 'y': 'partial', 'z': 'ok'}
[SCORING] Writing the neighborhood summary (LLM)
[LLM SAID] summarize (try 1): {"narrative": "About 815,813 people live in the area (density 8,104.2 per km2). 4 direct and 0 substitute competitors were found."}...
[VALIDATOR] summarize: passed
[RUN] Scan complete

=== FINAL ANSWER ===
Area:        pin (100.67 km2)
Scores:      competition X=30.2   footfall Y=33.6   customer fit Z=59.1   (None = NA)
Competitors: 4
Summary:     About 815,813 people live in the area (density 8,104.2 per km2). 4 direct and 0 substitute competitors were found.
  note: OpenStreetMap could not provide: offices, transit (NA).
Used:        4 Google requests, 2 model calls
Run folder:  <project>/agent_harness/_last_run
```

## Experiment A: the model invents a number (`SIMULATE = {"llm_lies"}`)

Command:
```bash
python -m agent_harness.harness   # after editing section 1 as described
```

```text
================================================================
MARKET SCOUT AGENT HARNESS (walkthrough)   MODE: MOCK (recorded data, $0)
================================================================
[RUN] Validating input
[YOU SENT] business type='Cake Shop', location='600116', level='pin'
[OSM] Locating 600116
[CODE RAN] osm.geocode_address  (stage 'geocode' is allowed to)
[OSM] Analysis area: pin (100.67 km2): 600116, Zone 11 Valasaravakkam, Chennai, Chennai Metropolita
[RUN] Planning searches for this business type (LLM)
[LLM SAID] expand (try 1): {"normalized_business_type": "cake shop", "direct_queries": ["cake shop", "bakery"], "substitute_queries": ["dessert shop"], "direct_place_types": ["c...
[VALIDATOR] expand: passed
[CENSUS] Loading population and age data...
[CODE RAN] worldpop.stats  (stage 'census' is allowed to)
[OSM] Mapping transit, offices, schools, hospitals and parking...
[CODE RAN] osm.anchors  (stage 'osm' is allowed to)
[PLACES] Finding competitors on Google Maps...
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[CENSUS] Loading population and age data: ok
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[OSM] Mapping transit, offices, schools, hospitals and parking: partial
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[PLACES] Finding competitors on Google Maps: ok
[SCORING] Computing metrics and scores (code, no model)
[CODE RAN] X=30.2  Y=33.6  Z=59.1   status={'x': 'ok', 'y': 'partial', 'z': 'ok'}
[SCORING] Writing the neighborhood summary (LLM)
[LLM SAID] summarize (try 1): {"narrative": "About 815,813 people live in the area (density 8,104.2 per km2). 4 direct and 0 substitute competitors were found. Analysts expect year...
[VALIDATOR] summarize: REJECTED -> ['these numbers do not appear in the data: 7,777,777']
[LLM SAID] summarize (try 2): {"narrative": "About 815,813 people live in the area (density 8,104.2 per km2). 4 direct and 0 substitute competitors were found."}...
[VALIDATOR] summarize: passed
[RUN] Scan complete

=== FINAL ANSWER ===
Area:        pin (100.67 km2)
Scores:      competition X=30.2   footfall Y=33.6   customer fit Z=59.1   (None = NA)
Competitors: 4
Summary:     About 815,813 people live in the area (density 8,104.2 per km2). 4 direct and 0 substitute competitors were found.
  note: OpenStreetMap could not provide: offices, transit (NA).
Used:        4 Google requests, 3 model calls
Run folder:  <project>/agent_harness/_last_run
```

## Experiment B: OpenStreetMap fails (`SIMULATE = {"osm"}`)

Command:
```bash
python -m agent_harness.harness   # after editing section 1 as described
```

```text
================================================================
MARKET SCOUT AGENT HARNESS (walkthrough)   MODE: MOCK (recorded data, $0)
================================================================
[RUN] Validating input
[YOU SENT] business type='Cake Shop', location='600116', level='pin'
[OSM] Locating 600116
[CODE RAN] osm.geocode_address  (stage 'geocode' is allowed to)
[OSM] Analysis area: pin (100.67 km2): 600116, Zone 11 Valasaravakkam, Chennai, Chennai Metropolita
[RUN] Planning searches for this business type (LLM)
[LLM SAID] expand (try 1): {"normalized_business_type": "cake shop", "direct_queries": ["cake shop", "bakery"], "substitute_queries": ["dessert shop"], "direct_place_types": ["c...
[VALIDATOR] expand: passed
[CENSUS] Loading population and age data...
[CODE RAN] worldpop.stats  (stage 'census' is allowed to)
[OSM] Mapping transit, offices, schools, hospitals and parking...
[OSM] Mapping transit, offices, schools, hospitals and parking: FAILED (layer disabled for testing) -> this part will be NA
[PLACES] Finding competitors on Google Maps...
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[CENSUS] Loading population and age data: ok
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[PLACES] Finding competitors on Google Maps: ok
[SCORING] Computing metrics and scores (code, no model)
[CODE RAN] X=30.2  Y=None  Z=59.1   status={'x': 'ok', 'y': 'null', 'z': 'ok'}
[SCORING] Writing the neighborhood summary (LLM)
[LLM SAID] summarize (try 1): {"narrative": "About 815,813 people live in the area (density 8,104.2 per km2). 4 direct and 0 substitute competitors were found."}...
[VALIDATOR] summarize: passed
[RUN] Scan complete

=== FINAL ANSWER ===
Area:        pin (100.67 km2)
Scores:      competition X=30.2   footfall Y=None   customer fit Z=59.1   (None = NA)
Competitors: 4
Summary:     About 815,813 people live in the area (density 8,104.2 per km2). 4 direct and 0 substitute competitors were found.
Used:        4 Google requests, 2 model calls
Run folder:  <project>/agent_harness/_last_run
```

## Experiment C: street level that works (`LEVEL = "area"`, `AREA_TEXT = "Porur Junction"`)

Command:
```bash
python -m agent_harness.harness   # after editing section 1 as described
```

```text
================================================================
MARKET SCOUT AGENT HARNESS (walkthrough)   MODE: MOCK (recorded data, $0)
================================================================
[RUN] Validating input
[YOU SENT] business type='Cake Shop', location='600116', level='area', area='Porur Junction'
[OSM] Locating 600116
[CODE RAN] osm.geocode_address  (stage 'geocode' is allowed to)
[OSM] Locating 'Porur Junction' inside PIN 600116
[CODE RAN] places.geocode_area  (stage 'geocode' is allowed to)
[OSM] Analysis area: address (16.0 km2): Porur Junction, Chennai, Tamil Nadu 600116
[RUN] Planning searches for this business type (LLM)
[LLM SAID] expand (try 1): {"normalized_business_type": "cake shop", "direct_queries": ["cake shop", "bakery"], "substitute_queries": ["dessert shop"], "direct_place_types": ["c...
[VALIDATOR] expand: passed
[CENSUS] Loading population and age data...
[CODE RAN] worldpop.stats  (stage 'census' is allowed to)
[OSM] Mapping transit, offices, schools, hospitals and parking...
[CODE RAN] osm.anchors  (stage 'osm' is allowed to)
[PLACES] Finding competitors on Google Maps...
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[CENSUS] Loading population and age data: ok
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[OSM] Mapping transit, offices, schools, hospitals and parking: partial
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[PLACES] Finding competitors on Google Maps: ok
[SCORING] Computing metrics and scores (code, no model)
[CODE RAN] X=30.2  Y=33.6  Z=84.1   status={'x': 'ok', 'y': 'partial', 'z': 'ok'}
[SCORING] Writing the neighborhood summary (LLM)
[LLM SAID] summarize (try 1): {"narrative": "About 815,813 people live in the area (density 50,988.3 per km2). 4 direct and 0 substitute competitors were found."}...
[VALIDATOR] summarize: passed
[RUN] Scan complete

=== FINAL ANSWER ===
Area:        address (16.0 km2)
Scores:      competition X=30.2   footfall Y=33.6   customer fit Z=84.1   (None = NA)
Competitors: 4
Summary:     About 815,813 people live in the area (density 50,988.3 per km2). 4 direct and 0 substitute competitors were found.
  note: OpenStreetMap could not provide: offices, transit (NA).
Used:        5 Google requests, 2 model calls
Run folder:  <project>/agent_harness/_last_run
```

## Experiment D: street level that falls back (`AREA_TEXT = "Marina Beach"`, outside PIN 600116)

Command:
```bash
python -m agent_harness.harness   # after editing section 1 as described
```

```text
================================================================
MARKET SCOUT AGENT HARNESS (walkthrough)   MODE: MOCK (recorded data, $0)
================================================================
[RUN] Validating input
[YOU SENT] business type='Cake Shop', location='600116', level='area', area='Marina Beach'
[OSM] Locating 600116
[CODE RAN] osm.geocode_address  (stage 'geocode' is allowed to)
[OSM] Locating 'Marina Beach' inside PIN 600116
[CODE RAN] places.geocode_area  (stage 'geocode' is allowed to)
[OSM] Street level not possible ('Marina Beach' could not be found inside PIN 600116.) -> using the whole PIN area
[OSM] Analysis area: pin (100.67 km2): 600116, Zone 11 Valasaravakkam, Chennai, Chennai Metropolita
[RUN] Planning searches for this business type (LLM)
[LLM SAID] expand (try 1): {"normalized_business_type": "cake shop", "direct_queries": ["cake shop", "bakery"], "substitute_queries": ["dessert shop"], "direct_place_types": ["c...
[VALIDATOR] expand: passed
[CENSUS] Loading population and age data...
[CODE RAN] worldpop.stats  (stage 'census' is allowed to)
[OSM] Mapping transit, offices, schools, hospitals and parking...
[CODE RAN] osm.anchors  (stage 'osm' is allowed to)
[PLACES] Finding competitors on Google Maps...
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[CENSUS] Loading population and age data: ok
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[OSM] Mapping transit, offices, schools, hospitals and parking: partial
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[PLACES] Finding competitors on Google Maps: ok
[SCORING] Computing metrics and scores (code, no model)
[CODE RAN] X=30.2  Y=33.6  Z=59.1   status={'x': 'ok', 'y': 'partial', 'z': 'ok'}
[SCORING] Writing the neighborhood summary (LLM)
[LLM SAID] summarize (try 1): {"narrative": "About 815,813 people live in the area (density 8,104.2 per km2). 4 direct and 0 substitute competitors were found."}...
[VALIDATOR] summarize: passed
[RUN] Scan complete

=== FINAL ANSWER ===
Area:        pin (100.67 km2)
Scores:      competition X=30.2   footfall Y=33.6   customer fit Z=59.1   (None = NA)
Competitors: 4
Summary:     About 815,813 people live in the area (density 8,104.2 per km2). 4 direct and 0 substitute competitors were found.
  note: Street / address level was not possible, so the whole PIN area was used.
  note: OpenStreetMap could not provide: offices, transit (NA).
Used:        5 Google requests, 2 model calls
Run folder:  <project>/agent_harness/_last_run
```

## Experiment E: the gate blocks a forbidden tool (`TRY_FORBIDDEN_TOOL = True`)

Command:
```bash
python -m agent_harness.harness   # after editing section 1 as described
```

```text
================================================================
MARKET SCOUT AGENT HARNESS (walkthrough)   MODE: MOCK (recorded data, $0)
================================================================
[RUN] Validating input
[YOU SENT] business type='Cake Shop', location='600116', level='pin'
[OSM] Locating 600116
[CODE RAN] osm.geocode_address  (stage 'geocode' is allowed to)
[OSM] Analysis area: pin (100.67 km2): 600116, Zone 11 Valasaravakkam, Chennai, Chennai Metropolita
[RUN] Planning searches for this business type (LLM)
[LLM SAID] expand (try 1): {"normalized_business_type": "cake shop", "direct_queries": ["cake shop", "bakery"], "substitute_queries": ["dessert shop"], "direct_place_types": ["c...
[VALIDATOR] expand: passed
[CENSUS] Loading population and age data...
[GATE BLOCKED] stage 'census' may not call 'places.search_text'
[CODE RAN] worldpop.stats  (stage 'census' is allowed to)
[OSM] Mapping transit, offices, schools, hospitals and parking...
[CODE RAN] osm.anchors  (stage 'osm' is allowed to)
[PLACES] Finding competitors on Google Maps...
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[CENSUS] Loading population and age data: ok
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[OSM] Mapping transit, offices, schools, hospitals and parking: partial
[CODE RAN] places.search_text  (stage 'places' is allowed to)
[PLACES] Finding competitors on Google Maps: ok
[SCORING] Computing metrics and scores (code, no model)
[CODE RAN] X=30.2  Y=33.6  Z=59.1   status={'x': 'ok', 'y': 'partial', 'z': 'ok'}
[SCORING] Writing the neighborhood summary (LLM)
[LLM SAID] summarize (try 1): {"narrative": "About 815,813 people live in the area (density 8,104.2 per km2). 4 direct and 0 substitute competitors were found."}...
[VALIDATOR] summarize: passed
[RUN] Scan complete

=== FINAL ANSWER ===
Area:        pin (100.67 km2)
Scores:      competition X=30.2   footfall Y=33.6   customer fit Z=59.1   (None = NA)
Competitors: 4
Summary:     About 815,813 people live in the area (density 8,104.2 per km2). 4 direct and 0 substitute competitors were found.
  note: OpenStreetMap could not provide: offices, transit (NA).
Used:        4 Google requests, 2 model calls
Run folder:  <project>/agent_harness/_last_run
```
