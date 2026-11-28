#!/usr/bin/env python3
"""Collect mosques, madrasas and yatimkhanas per union from the Google Places API (New), Text Search.

Uses the official API (no browser scraping), so there is nothing to get banned for: it is metered
and quota-limited instead. The API key is injected by the session proxy for places.googleapis.com
(or read from GOOGLE_MAPS_API_KEY when run on the laptop).

Usage:
  collect_places.py --unions data/bd_unions_master.csv --out data/raw \
      [--district Jashore] [--upazila Jhikargachha] [--limit-unions N] \
      [--tier pro|enterprise] [--max-requests 300] [--qps 2] [--radius 3500]

Resumable: a union/query already in data/raw/progress.jsonl is skipped.
"""
import argparse, csv, json, math, os, random, sys, time, urllib.error, urllib.request

ENDPOINT = "https://places.googleapis.com/v1/places:searchText"

# category -> list of (textQuery, languageCode, includedType or None)
QUERIES = {
    "mosque":     [("মসজিদ", "bn", "mosque"), ("mosque", "en", "mosque")],
    "madrasa":    [("কওমি মাদ্রাসা", "bn", None), ("madrasa", "en", None)],
    "yatimkhana": [("এতিমখানা", "bn", None), ("orphanage lillah boarding", "en", None)],
}

FIELDS_PRO = ["id", "displayName", "formattedAddress", "location", "types", "primaryType",
              "googleMapsUri", "businessStatus", "addressComponents"]
FIELDS_ENTERPRISE = FIELDS_PRO + ["nationalPhoneNumber", "internationalPhoneNumber", "websiteUri",
                                  "rating", "userRatingCount", "regularOpeningHours"]
# USD per 1,000 requests, used only for the running estimate. Check current Google pricing.
PRICE = {"pro": 32.0, "enterprise": 35.0}


def post(body, field_mask, key, retries=6):
    headers = {"Content-Type": "application/json", "X-Goog-FieldMask": field_mask,
               "X-Goog-Api-Key": key or "injected-by-proxy"}
    data = json.dumps(body).encode()
    for attempt in range(retries):
        req = urllib.request.Request(ENDPOINT, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:500]
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(min(60, 2 ** attempt + random.random()))
                continue
            raise SystemExit(f"HTTP {e.code}: {msg}")
        except urllib.error.URLError as e:
            if attempt < retries - 1:
                time.sleep(2 ** attempt); continue
            raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--unions", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--division"); ap.add_argument("--district"); ap.add_argument("--upazila")
    ap.add_argument("--limit-unions", type=int)
    ap.add_argument("--categories", default="mosque,madrasa,yatimkhana")
    ap.add_argument("--tier", choices=["pro", "enterprise"], default="enterprise")
    ap.add_argument("--max-requests", type=int, default=300, help="hard budget cap for this run")
    ap.add_argument("--qps", type=float, default=2.0, help="requests per second (polite pacing)")
    ap.add_argument("--radius", type=float, default=3500.0, help="location bias radius, metres")
    ap.add_argument("--max-pages", type=int, default=3)
    a = ap.parse_args()

    key = os.environ.get("GOOGLE_MAPS_API_KEY", "")
    fields = FIELDS_ENTERPRISE if a.tier == "enterprise" else FIELDS_PRO
    mask = ",".join("places." + f for f in fields) + ",nextPageToken"
    os.makedirs(a.out, exist_ok=True)
    prog_path, place_path = f"{a.out}/progress.jsonl", f"{a.out}/places.jsonl"

    done = set()
    if os.path.exists(prog_path):
        for line in open(prog_path, encoding="utf-8"):
            p = json.loads(line); done.add((p["union_id"], p["query"]))

    unions = list(csv.DictReader(open(a.unions, encoding="utf-8-sig")))
    sel = [u for u in unions
           if (not a.division or u["division_en"].lower() == a.division.lower())
           and (not a.district or u["district_en"].lower() == a.district.lower())
           and (not a.upazila or u["upazila_en"].lower() == a.upazila.lower())]
    if a.limit_unions: sel = sel[:a.limit_unions]
    cats = a.categories.split(",")
    print(f"{len(sel)} unions selected, categories {cats}, tier {a.tier}, cap {a.max_requests} requests")

    n_req, n_new, gap = 0, 0, 1.0 / a.qps
    with open(prog_path, "a", encoding="utf-8") as prog, open(place_path, "a", encoding="utf-8") as out:
        for u in sel:
            where = f"{u['union_en']}, {u['upazila_en']}, {u['district_en']}, Bangladesh"
            where_bn = f"{u['union_bn']}, {u['upazila_bn']}, {u['district_bn']}"
            for cat in cats:
                for text, lang, itype in QUERIES[cat]:
                    q = f"{text} {where_bn if lang == 'bn' else where}"
                    if (u["union_id"], q) in done: continue
                    body = {"textQuery": q, "languageCode": lang, "regionCode": "BD", "pageSize": 20}
                    if itype: body.update(includedType=itype, strictTypeFiltering=True)
                    if u["lat"] and u["lon"]:
                        body["locationBias"] = {"circle": {"center": {"latitude": float(u["lat"]),
                                                "longitude": float(u["lon"])}, "radius": a.radius}}
                    pages, found = 0, 0
                    while True:
                        if n_req >= a.max_requests:
                            print(f"budget cap reached ({n_req} requests); stopping cleanly, rerun to resume")
                            return report(n_req, n_new, a.tier)
                        time.sleep(gap * (0.8 + 0.4 * random.random()))
                        res = post(body, mask, key); n_req += 1; pages += 1
                        for p in res.get("places", []):
                            out.write(json.dumps({"union_id": u["union_id"], "category_query": cat,
                                                  "query": q, "place": p}, ensure_ascii=False) + "\n")
                            found += 1; n_new += 1
                        tok = res.get("nextPageToken")
                        if not tok or pages >= a.max_pages: break
                        body = {"textQuery": q, "pageToken": tok, "pageSize": 20}
                    prog.write(json.dumps({"union_id": u["union_id"], "query": q, "pages": pages,
                                           "results": found, "ts": time.time()}, ensure_ascii=False) + "\n")
                    prog.flush(); out.flush()
            print(f"  {u['district_en']} / {u['upazila_en']} / {u['union_en']}: done ({n_req} requests so far)")
    report(n_req, n_new, a.tier)


def report(n_req, n_new, tier):
    print(f"requests this run: {n_req} | result rows: {n_new} | est. cost before free tier: "
          f"${n_req * PRICE[tier] / 1000:.2f}")


if __name__ == "__main__":
    main()
