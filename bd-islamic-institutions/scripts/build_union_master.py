#!/usr/bin/env python3
"""Build data/bd_unions_master.csv: every union with its upazila/district/division (bn + en),
BBS code and centre coordinates, from the open bangladesh-geocode dataset, cross-checked
against the owner's District-Upazila-Union.xlsx. Usage: build_union_master.py <ref_dir> <owner_xlsx> <out_dir>"""
import csv, json, sys, unicodedata
from collections import Counter
import openpyxl

ref, xlsx, out = sys.argv[1:4]

def table(name):
    d = json.load(open(f"{ref}/{name}.json", encoding="utf-8"))
    return [x for x in d if x.get("type") == "table"][0]["data"]

def norm(s):
    s = unicodedata.normalize("NFC", str(s or "")).replace("\xa0", " ").strip()
    return " ".join(s.split())

dv = {r["id"]: r for r in table("divisions")}
ds = {r["id"]: r for r in table("districts")}
up = {r["id"]: r for r in table("upazilas")}
un = table("unions")

# owner's file: wide layout, one row per upazila, unions across columns; division/district carried down
owner = set()
wb = openpyxl.load_workbook(xlsx, read_only=True)
div = dis = None
for r in list(wb["Sheet1"].iter_rows(values_only=True))[1:]:
    if r[1]: div = norm(r[1])
    if r[2]: dis = norm(r[2])
    if r[3]:
        for c in r[4:]:
            if c and norm(c):
                owner.add((dis, norm(r[3]), norm(c)))

rows, seen_owner = [], set()
for u in un:
    p = up[u["upazilla_id"]]; d = ds[p["district_id"]]; v = dv[d["division_id"]]
    key = (norm(d["bn_name"]), norm(p["bn_name"]), norm(u["bn_name"]))
    in_owner = key in owner
    if in_owner: seen_owner.add(key)
    rows.append({
        "union_id": u["id"], "bbs_code": u.get("bbs_code", ""),
        "division_en": v["name"], "division_bn": norm(v["bn_name"]),
        "district_en": d["name"], "district_bn": norm(d["bn_name"]),
        "upazila_en": p["name"], "upazila_bn": norm(p["bn_name"]),
        "union_en": u["name"], "union_bn": norm(u["bn_name"]),
        "lat": u.get("lat", ""), "lon": u.get("lon", ""), "website": u.get("url", ""),
        "in_owner_file": "yes" if in_owner else "no",
        "source": "nuhil/bangladesh-geocode (bd-geocode-pipeline)",
    })

with open(f"{out}/bd_unions_master.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

unmatched = sorted(owner - seen_owner)
with open(f"{out}/owner_file_unmatched.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f); w.writerow(["district_bn", "upazila_bn", "union_bn (owner spelling)"]); w.writerows(unmatched)

no_coord = sum(1 for r in rows if not r["lat"] or not r["lon"])
print(f"unions {len(rows)} | upazilas {len(up)} | districts {len(ds)} | divisions {len(dv)}")
print(f"owner file: {len(owner)} unions, matched {len(seen_owner)}, unmatched {len(unmatched)}")
print(f"unions missing coordinates: {no_coord}")
print("per division:", dict(Counter(r['division_en'] for r in rows)))
