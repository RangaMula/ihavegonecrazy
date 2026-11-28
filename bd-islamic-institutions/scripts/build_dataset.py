#!/usr/bin/env python3
"""Dedupe raw Places results, assign each place to its nearest union centre, and classify it
(mosque / qawmi madrasa / alia madrasa / hafizia-nurani / yatimkhana / other) with Claude Haiku
via OpenRouter. Writes data/institutions.csv and a per-union count table.

Usage: build_dataset.py --unions data/bd_unions_master.csv --raw data/raw --out data \
           [--model anthropic/claude-haiku-5.5] [--batch 40] [--no-llm]
"""
import argparse, csv, json, math, os, re, urllib.request
from collections import Counter, defaultdict

OR_URL = "https://openrouter.ai/api/v1/chat/completions"
CATS = ["mosque", "qawmi_madrasa", "alia_madrasa", "hafizia_nurani_madrasa", "madrasa_unknown_type",
        "yatimkhana", "mosque_madrasa_complex", "madrasa_with_yatimkhana", "other"]


def haversine(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def rule_category(name, types):
    n = name.lower()
    yatim = re.search(r"এতিম|ইয়াতিম|yatim|etim|orphan|lillah|লিল্লাহ", n)
    madrasa = re.search(r"madras|মাদ্রাসা|মাদরাসা|hafiz|hifz|হাফিজ|হিফজ|হেফজ|jamia|জামিয়া|darul ulum|দারুল উলুম", n)
    mosque = "mosque" in types or re.search(r"masjid|mosque|মসজিদ", n)
    if yatim and madrasa: base = "madrasa_with_yatimkhana"
    elif mosque and madrasa: base = "mosque_madrasa_complex"
    elif yatim: base = "yatimkhana"
    elif re.search(r"কওমি|qawmi|qaumi|kawmi|jamia|জামিয়া|darul ulum|দারুল উলুম", n): base = "qawmi_madrasa"
    elif re.search(r"alim|fazil|kamil|dakhil|আলিম|ফাজিল|কামিল|দাখিল", n): base = "alia_madrasa"
    elif re.search(r"hafiz|hifz|nurani|noorani|হাফিজ|হিফজ|নূরানী|নুরানী", n): base = "hafizia_nurani_madrasa"
    elif re.search(r"madras|মাদ্রাসা|মাদরাসা", n): base = "madrasa_unknown_type"
    elif "mosque" in types or re.search(r"masjid|mosque|মসজিদ|jame|জামে", n): base = "mosque"
    else: base = "other"
    return base


def llm_classify(batch, model):
    items = [{"i": i, "name": p["name"], "types": p["types"][:6], "address": p["address"][:120]}
             for i, p in enumerate(batch)]
    prompt = ("Classify each Bangladeshi place. Categories: " + ", ".join(CATS) + ". "
              "qawmi_madrasa = Deobandi/Befaq-affiliated (often 'Jamia', 'Darul Uloom', 'Qawmi'); "
              "alia_madrasa = government-board (Dakhil/Alim/Fazil/Kamil); hafizia_nurani_madrasa = Quran "
              "memorisation/Nurani; yatimkhana = orphanage/lillah boarding. Use madrasa_unknown_type when the "
              "type cannot be told from the name. Reply ONLY with JSON: [{\"i\":0,\"category\":\"...\","
              "\"confidence\":0.0-1.0,\"name_en\":\"English transliteration\"}].\n" + json.dumps(items, ensure_ascii=False))
    body = {"model": model, "temperature": 0, "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request(OR_URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + os.environ.get("OPENROUTER_API_KEY", "injected-by-proxy")})
    with urllib.request.urlopen(req, timeout=120) as r:
        txt = json.load(r)["choices"][0]["message"]["content"]
    m = re.search(r"\[.*\]", txt, re.S)
    return {d["i"]: d for d in json.loads(m.group(0))} if m else {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--unions", required=True); ap.add_argument("--raw", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="anthropic/claude-haiku-5.5"); ap.add_argument("--batch", type=int, default=40)
    ap.add_argument("--no-llm", action="store_true")
    a = ap.parse_args()

    unions = {u["union_id"]: u for u in csv.DictReader(open(a.unions, encoding="utf-8-sig"))}
    centres = [(float(u["lat"]), float(u["lon"]), uid) for uid, u in unions.items() if u["lat"] and u["lon"]]

    places, hits = {}, defaultdict(set)
    for line in open(f"{a.raw}/places.jsonl", encoding="utf-8"):
        r = json.loads(line); p = r["place"]; pid = p["id"]
        hits[pid].add(r["category_query"])
        if pid in places: continue
        loc = p.get("location", {})
        lat, lon = loc.get("latitude"), loc.get("longitude")
        near, dist = r["union_id"], None
        if lat is not None and centres:
            d, uid = min((haversine((lat, lon), (c[0], c[1])), c[2]) for c in centres)
            near, dist = uid, round(d, 2)
        u = unions[near]
        places[pid] = {
            "place_id": pid, "name": p.get("displayName", {}).get("text", ""), "category": "",
            "category_source": "", "confidence": "", "name_en": "",
            "address": p.get("formattedAddress", ""), "lat": lat, "lon": lon,
            "phone": p.get("nationalPhoneNumber", ""), "phone_intl": p.get("internationalPhoneNumber", ""),
            "website": p.get("websiteUri", ""), "rating": p.get("rating", ""), "reviews": p.get("userRatingCount", ""),
            "business_status": p.get("businessStatus", ""), "types": ",".join(p.get("types", [])),
            "maps_url": p.get("googleMapsUri", ""),
            "hours": " | ".join(p.get("regularOpeningHours", {}).get("weekdayDescriptions", [])),
            "division_en": u["division_en"], "district_en": u["district_en"], "upazila_en": u["upazila_en"],
            "union_en": u["union_en"], "union_bn": u["union_bn"], "union_id": near, "km_to_union_centre": dist,
            "queried_union_id": r["union_id"],
        }
    rows = list(places.values())
    for row in rows:
        row["category"] = rule_category(row["name"], row["types"]); row["category_source"] = "rules"

    if not a.no_llm:
        todo = [r for r in rows if r["category"] in ("other", "madrasa_unknown_type", "mosque")]
        for s in range(0, len(todo), a.batch):
            chunk = todo[s:s + a.batch]
            try:
                res = llm_classify([{"name": r["name"], "types": r["types"].split(","), "address": r["address"]} for r in chunk], a.model)
            except Exception as e:  # e.g. 402 no OpenRouter credit: keep the keyword-rule categories
                print(f"LLM step skipped ({e}); keeping rule-based categories for the rest"); break
            for i, r in enumerate(chunk):
                if i in res and res[i].get("category") in CATS:
                    r.update(category=res[i]["category"], confidence=res[i].get("confidence", ""),
                             name_en=res[i].get("name_en", ""), category_source="haiku")
            print(f"classified {min(s + a.batch, len(todo))}/{len(todo)}")

    keep = [r for r in rows if r["category"] != "other"]
    with open(f"{a.out}/institutions.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(keep)
    with open(f"{a.out}/excluded_other.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows([r for r in rows if r["category"] == "other"])

    counts = defaultdict(Counter)
    for r in keep: counts[r["union_id"]][r["category"]] += 1
    with open(f"{a.out}/counts_by_union.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["district_en", "upazila_en", "union_en", "union_bn"] + CATS[:-1] + ["total"])
        for uid, c in sorted(counts.items(), key=lambda kv: (unions[kv[0]]["district_en"], unions[kv[0]]["upazila_en"])):
            u = unions[uid]; w.writerow([u["district_en"], u["upazila_en"], u["union_en"], u["union_bn"]] +
                                        [c.get(k, 0) for k in CATS[:-1]] + [sum(c.values())])
    print(f"unique places {len(rows)} | kept {len(keep)} | excluded as other {len(rows) - len(keep)}")
    print("by category:", dict(Counter(r['category'] for r in keep)))


if __name__ == "__main__":
    main()
