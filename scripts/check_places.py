import os, json, requests, _env
FM = "places.id,places.displayName,places.formattedAddress,places.shortFormattedAddress,places.addressComponents,places.location,places.googleMapsUri,places.primaryType,places.types,places.businessStatus,places.priceLevel,places.priceRange,places.rating,places.userRatingCount,places.regularOpeningHours,places.websiteUri,places.photos,nextPageToken"
url = "https://places.googleapis.com/v1/places:searchText"
H = {"Content-Type": "application/json", "X-Goog-Api-Key": os.environ["GOOGLE_PLACES_API_KEY"], "X-Goog-FieldMask": FM}
body = {"textQuery": "cake shop in 600116 Chennai", "pageSize": 2, "regionCode": "IN"}
out = []
for i in range(2):
    r = requests.post(url, headers=H, json=body, timeout=30)
    print("page", i + 1, "status", r.status_code)
    j = r.json(); out.append({"request": body, "status": r.status_code, "response": j})
    if r.status_code != 200: print(json.dumps(j)[:500]); break
    for p in j.get("places", []):
        print(" -", p["displayName"]["text"], "|", p.get("rating"), p.get("userRatingCount"), "| priceLevel:", p.get("priceLevel"), "| priceRange:", p.get("priceRange"), "|", p.get("primaryType"))
    tok = j.get("nextPageToken"); print(" nextPageToken:", bool(tok))
    if not tok: break
    body = {**body, "pageToken": tok}
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixtures", "raw", "google_places_600116_cake_shop.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
