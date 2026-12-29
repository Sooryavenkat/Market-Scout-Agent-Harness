import os, httpx, asyncio
from ..budget import BudgetExceeded
FIELDS = ("places.id,places.displayName,places.formattedAddress,places.shortFormattedAddress,places.addressComponents,places.location,"
          "places.googleMapsUri,places.primaryType,places.types,places.businessStatus,places.priceLevel,places.priceRange,places.rating,"
          "places.userRatingCount,places.regularOpeningHours,places.websiteUri,nextPageToken")
URL = "https://places.googleapis.com/v1/places:searchText"

class PlacesError(Exception): pass

class GooglePlaces:
    def __init__(self, client=None): self.client = client
    async def search(self, text_query, bbox, max_pages=3, budget=None, tile_depth=0, plain_query=None):
        """One search over bbox. If it hits the 60-result cap and tile_depth > 0, the box is split into 4 and each quarter is searched
        (recursively, up to tile_depth levels), results merged by place id. plain_query (no place name) is used for the quarters because the
        rectangle already restricts the area. cap_hit stays True only if a smallest cell was still capped or the request budget ran out."""
        first = await self._search_one(text_query, bbox, max_pages, budget)
        if not (first["cap_hit"] and tile_depth > 0): return {**first, "cells": 1}
        merged = {p["id"]: p for p in first["places"] if p.get("id")}; pages = first["pages"]; cells = 1; cap = False
        S, N, W, E = bbox; mlat, mlon = (S + N) / 2, (W + E) / 2
        quarters = [(S, mlat, W, mlon), (S, mlat, mlon, E), (mlat, N, W, mlon), (mlat, N, mlon, E)]
        async def one(q):
            try: return await self.search(plain_query or text_query, list(q), max_pages, budget, tile_depth - 1, plain_query)
            except BudgetExceeded: return {"places": [], "pages": 0, "cap_hit": True, "cells": 0}
        for r in await asyncio.gather(*(one(q) for q in quarters)):
            for p in r["places"]:
                if p.get("id"): merged[p["id"]] = p
            pages += r["pages"]; cells += r["cells"]; cap = cap or r["cap_hit"]
        return {"places": list(merged.values()), "pages": pages, "cap_hit": cap, "cells": cells}

    async def geocode_area(self, text, budget=None, limit=5, bias_bbox=None):
        """Resolve a street / area / landmark text to candidates [{display_name, lat, lon}] (one Places request)."""
        key = os.environ.get("GOOGLE_PLACES_API_KEY")
        if not key: raise PlacesError("GOOGLE_PLACES_API_KEY is not set")
        if budget: budget.use_places()
        H = {"Content-Type": "application/json", "X-Goog-Api-Key": key, "X-Goog-FieldMask": "places.displayName,places.formattedAddress,places.location,places.primaryType,places.types"}
        c = self.client or httpx.AsyncClient(timeout=20)
        body = {"textQuery": text, "pageSize": limit, "regionCode": "IN"}
        if bias_bbox: S, N, W, E = bias_bbox; body["locationBias"] = {"rectangle": {"low": {"latitude": S, "longitude": W}, "high": {"latitude": N, "longitude": E}}}
        r = await c.post(URL, headers=H, json=body)
        if r.status_code != 200: raise PlacesError(f"Places API HTTP {r.status_code}")
        out = []
        for p in r.json().get("places", []):
            if p.get("primaryType") == "postal_code" or "postal_code" in (p.get("types") or []): continue   # the PIN centre itself is not a street / area
            loc = p.get("location") or {}
            if loc.get("latitude") is None or loc.get("longitude") is None: continue
            out.append({"display_name": (p.get("formattedAddress") or (p.get("displayName") or {}).get("text") or text), "name": (p.get("displayName") or {}).get("text", ""),
                        "lat": loc["latitude"], "lon": loc["longitude"]})
        return out

    async def _search_one(self, text_query, bbox, max_pages=3, budget=None):
        key = os.environ.get("GOOGLE_PLACES_API_KEY")
        if not key: raise PlacesError("GOOGLE_PLACES_API_KEY is not set")
        S, N, W, E = bbox
        body = {"textQuery": text_query, "pageSize": 20, "regionCode": "IN",
                "locationRestriction": {"rectangle": {"low": {"latitude": S, "longitude": W}, "high": {"latitude": N, "longitude": E}}}}
        H = {"Content-Type": "application/json", "X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS}
        c = self.client or httpx.AsyncClient(timeout=20)
        places, pages, more = [], 0, False
        for _ in range(max_pages):
            if budget: budget.use_places()
            for attempt in range(3):
                r = await c.post(URL, headers=H, json=body)
                if r.status_code in (429, 500, 502, 503, 504) and attempt < 2: await asyncio.sleep(1.5 * (attempt + 1)); continue
                break
            if r.status_code != 200: raise PlacesError(f"Places API HTTP {r.status_code}")
            j = r.json(); pages += 1; places += j.get("places", [])
            tok = j.get("nextPageToken"); more = bool(tok)
            if not tok: break
            body = {**body, "pageToken": tok}
        # cap_hit: the 60-result maximum was reached, or more pages existed than our per-search page limit allowed
        return {"places": places, "pages": pages, "cap_hit": len(places) >= 60 or more}
