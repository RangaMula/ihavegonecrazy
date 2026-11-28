# BD Islamic Institutions Map

Mosques, qawmi (and other) madrasas and yatimkhanas in every union of Bangladesh, from Google Maps data.

## Status (28 Nov 2026)
- [x] **Union master updated**: `data/bd_unions_master.csv` - 8 divisions, 64 districts, 495 upazilas, 4,540 unions,
      Bangla + English names, BBS codes, union-centre coordinates (150 unions still lack coordinates).
      All 102 unions in the owner's `District-Upazila-Union.xlsx` matched.
- [x] Collector `scripts/collect_places.py` (Google Places API (New) Text Search, official and metered; resumable; hard
      request cap; polite pacing; Bangla + English queries per category; location bias on each union centre).
- [x] Builder `scripts/build_dataset.py` (dedupe by place ID, nearest-union assignment, keyword rules +
      Claude Haiku 5.5 via OpenRouter for classification, per-union counts). Tested on sample data.
- [ ] Google Maps Platform API key (Places API (New) enabled, billing on) - **not provided yet**.
- [ ] OpenRouter credits - the account has never bought credits (402); rules-only classification until topped up.
- [ ] Pilot: Jashore / Jhikargachha (11 unions), then scale by division.

## Run
```bash
python scripts/build_union_master.py ref/ <owner_xlsx> data/        # already done
python scripts/collect_places.py --unions data/bd_unions_master.csv --out data/raw \
       --district Jashore --upazila Jhikargachha --max-requests 200     # pilot
python scripts/build_dataset.py --unions data/bd_unions_master.csv --raw data/raw --out data
```
On the laptop set `GOOGLE_MAPS_API_KEY` and `OPENROUTER_API_KEY`; in a cloud session the proxy injects them once
saved in the environment's network secrets.

## Outputs
- `data/institutions.csv` - one row per place: category, name, English name, address, lat/lon, phone, website,
  rating, reviews, opening hours, Google Maps link, division/district/upazila/union.
- `data/counts_by_union.csv` - counts per union and category.
- `data/excluded_other.csv` - results that matched a query but are not one of the target institutions.

## Cost guide (check current Google pricing)
~4,540 unions x 6 queries x up to 3 pages: roughly 30,000-45,000 requests for the whole country.
At ~USD 32-35 per 1,000 Text Search requests that is about USD 1,000-1,600 before Google's monthly free usage;
a one-upazila pilot is ~100-200 requests. Haiku classification of ~300k names costs well under USD 50.
