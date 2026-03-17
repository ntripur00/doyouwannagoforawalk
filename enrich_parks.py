"""
enrich_parks.py  —  Foursquare Places enrichment
─────────────────────────────────────────────────────────────────────
SETUP: Paste your Foursquare API key on the line below (FSQ_API_KEY = "...")

USAGE:
  pip3 install requests
  python3 enrich_parks.py

SAFE TO RUN MULTIPLE TIMES:
  - Results cached in fsq_cache.json — never re-fetches a park already done
  - Saves after every single park — crash/Ctrl+C → just run again to resume
"""

import requests, json, os, time, sys
from datetime import datetime

# ─────────────────────────────────────────────────────────────────
# ▼▼▼  PASTE YOUR FOURSQUARE API KEY HERE  ▼▼▼
FSQ_API_KEY = "fsq3m7tAJFPwAYnY+T4LLrCQYYxGYyMBoiM1GuF6wVgBE+I="
# ▲▲▲  PASTE YOUR FOURSQUARE API KEY HERE  ▲▲▲
# ─────────────────────────────────────────────────────────────────

INPUT_FILE  = "parks.json"
CACHE_FILE  = "fsq_cache.json"
OUTPUT_FILE = "parks_enriched.json"

SEARCH_RADIUS = 150   # meters
MAX_PHOTOS    = 3
DELAY         = 0.3   # seconds between calls
TIMEOUT       = 15    # seconds per request
MAX_RETRIES   = 3     # retry failed requests this many times

HEADERS = {
    "Authorization": FSQ_API_KEY,
    "Accept":        "application/json",
}


# ── HELPERS ───────────────────────────────────────────────────────

def load_json(path, default):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return default

def save_json(path, data):
    """Atomic save — never corrupts the file."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)

def get(url, params=None, retries=MAX_RETRIES):
    """GET with automatic retry on timeout or server error."""
    for attempt in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, params=params, timeout=TIMEOUT)
            if r.status_code == 429:
                wait = 60
                print(f"\n    ⏳ Rate limited — waiting {wait}s...", end="", flush=True)
                time.sleep(wait)
                continue
            if r.status_code == 401:
                print("\n\n❌  401 Unauthorized — your API key is wrong or expired.")
                print("    Check FSQ_API_KEY at the top of this script.\n")
                sys.exit(1)
            return r
        except requests.exceptions.Timeout:
            if attempt < retries - 1:
                wait = 2 ** attempt  # 1s, 2s, 4s
                print(f"\n    ⏳ Timeout, retrying in {wait}s...", end="", flush=True)
                time.sleep(wait)
            else:
                raise
        except requests.exceptions.ConnectionError as e:
            if attempt < retries - 1:
                time.sleep(2)
            else:
                raise
    return None


# ── FOURSQUARE CALLS ──────────────────────────────────────────────

def search_place(lat, lng, name):
    """Find the Foursquare place closest to our OSM pin."""
    # Try tight radius first with dog park category
    searches = [
        {"ll": f"{lat},{lng}", "radius": 200,  "query": name,       "limit": 3, "fields": "fsq_id,name,distance"},
        {"ll": f"{lat},{lng}", "radius": 500,  "query": "dog park", "limit": 5, "fields": "fsq_id,name,distance"},
        {"ll": f"{lat},{lng}", "radius": 1000, "query": "dog park", "limit": 5, "fields": "fsq_id,name,distance"},
    ]

    for params in searches:
        try:
            r = get("https://api.foursquare.com/v3/places/search", params)
            if r is None: continue
            results = r.json().get("results", [])
            if results:
                best = min(results, key=lambda x: x.get("distance", 9999))
                return best["fsq_id"], best.get("name", "")
        except Exception as e:
            print(f"\n    ⚠ Search error ({type(e).__name__})", end="", flush=True)
            time.sleep(1)
            continue

    return None, None


def get_details(fsq_id):
    """Get full place details."""
    fields = ",".join([
        "name", "location", "tel", "website",
        "hours", "rating", "stats",
        "description", "tastes", "popularity",
    ])
    try:
        r = get(f"https://api.foursquare.com/v3/places/{fsq_id}", {"fields": fields})
        if r is None: return {}
        d = r.json()

        hours_obj  = d.get("hours", {})
        open_now   = hours_obj.get("open_now")
        regular    = hours_obj.get("regular", [])
        days       = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]
        hours_lines = []
        for h in regular:
            day_idx = h.get("day", 1) - 1
            day     = days[day_idx] if 0 <= day_idx < 7 else ""
            o, c    = h.get("open",""), h.get("close","")
            if day and o:
                hours_lines.append(f"{day}: {o[:2]}:{o[2:]} – {c[:2]}:{c[2:]}")

        loc = d.get("location", {})
        return {
            "fsq_id":          fsq_id,
            "fsq_name":        d.get("name"),
            "fsq_address":     loc.get("formatted_address",""),
            "fsq_phone":       d.get("tel"),
            "fsq_website":     d.get("website"),
            "fsq_rating_raw":  d.get("rating"),
            "fsq_rating":      round(d.get("rating",0)/2, 1) if d.get("rating") else None,
            "fsq_checkins":    d.get("stats",{}).get("total_checkins"),
            "fsq_tips_count":  d.get("stats",{}).get("total_tips"),
            "fsq_open_now":    open_now,
            "fsq_hours":       hours_lines or ([hours_obj.get("display","")] if hours_obj.get("display") else []),
            "fsq_tastes":      d.get("tastes", []),
            "fsq_popularity":  d.get("popularity"),
            "fsq_description": d.get("description",""),
            "fsq_fetched_at":  datetime.utcnow().isoformat(),
        }
    except Exception as e:
        print(f"\n    ⚠ Details error ({type(e).__name__})", end="", flush=True)
    return {}


def get_photos(fsq_id):
    """Fetch up to MAX_PHOTOS photos."""
    try:
        r = get(
            f"https://api.foursquare.com/v3/places/{fsq_id}/photos",
            {"limit": MAX_PHOTOS, "sort": "POPULAR"}
        )
        if r is None: return []
        photos = []
        for p in r.json():
            pre, suf = p.get("prefix",""), p.get("suffix","")
            if pre and suf:
                photos.append({
                    "url":    f"{pre}800x600{suf}",
                    "url_sm": f"{pre}400x300{suf}",
                    "width":  p.get("width"),
                    "height": p.get("height"),
                })
        return photos
    except Exception:
        return []


def get_tips(fsq_id, limit=3):
    """Fetch top tips/reviews."""
    try:
        r = get(
            f"https://api.foursquare.com/v3/places/{fsq_id}/tips",
            {"limit": limit, "sort": "POPULAR", "fields": "text,created_at,agree_count"}
        )
        if r is None: return []
        tips = []
        for t in r.json():
            text = (t.get("text") or "").strip()
            if text and len(text) > 10:
                tips.append({
                    "text":        text[:280],
                    "created_at":  t.get("created_at",""),
                    "agree_count": t.get("agree_count",0),
                })
        return tips
    except Exception:
        return []


# ── MERGE ─────────────────────────────────────────────────────────

def merge(park, fsq):
    p = dict(park)
    osm_name = p.get("name","")
    fsq_name = fsq.get("fsq_name","")
    if (not osm_name or osm_name == "Unnamed Dog Park") and fsq_name:
        p["name"] = fsq_name
    if not p.get("address") and fsq.get("fsq_address"):
        p["address"] = fsq["fsq_address"]
    if not p.get("phone") and fsq.get("fsq_phone"):
        p["phone"] = fsq["fsq_phone"]
    if not p.get("website") and fsq.get("fsq_website"):
        p["website"] = fsq["fsq_website"]
    if not p.get("description") and fsq.get("fsq_description"):
        p["description"] = fsq["fsq_description"]
    p.update({
        "fsq_place_id":   fsq.get("fsq_id"),
        "fsq_rating":     fsq.get("fsq_rating"),
        "fsq_checkins":   fsq.get("fsq_checkins"),
        "fsq_open_now":   fsq.get("fsq_open_now"),
        "fsq_hours":      fsq.get("fsq_hours", []),
        "fsq_photos":     fsq.get("fsq_photos", []),
        "fsq_tips":       fsq.get("fsq_tips", []),
        "fsq_tastes":     fsq.get("fsq_tastes", []),
        "fsq_fetched_at": fsq.get("fsq_fetched_at"),
    })
    return p


# ── MAIN ──────────────────────────────────────────────────────────

def main():
    # Validate key
    if FSQ_API_KEY in ("PASTE_YOUR_KEY_HERE", "", None):
        print("\n❌  You need to paste your Foursquare API key into the script!")
        print("    Open enrich_parks.py and replace PASTE_YOUR_KEY_HERE\n")
        sys.exit(1)

    if not FSQ_API_KEY.upper().startswith("FSQ3") and len(FSQ_API_KEY) < 20:
        print(f"\n⚠️   Key looks short: '{FSQ_API_KEY[:10]}...' — double check it's the full key\n")

    # Test key with a quick call before processing everything
    print("🔑  Testing API key...", end="", flush=True)
    try:
        test = requests.get(
            "https://api.foursquare.com/v3/places/search",
            headers=HEADERS,
            params={"ll": "35.78,-78.64", "limit": "1", "radius": "100"},
            timeout=10
        )
        if test.status_code == 401:
            print(" ❌  Invalid key — check FSQ_API_KEY in this script")
            sys.exit(1)
        elif test.status_code == 200:
            print(" ✅  Key works!\n")
        else:
            print(f" ⚠  Status {test.status_code} — continuing anyway\n")
    except Exception as e:
        print(f" ⚠  Could not test ({e}) — continuing anyway\n")

    # Load parks
    parks = load_json(INPUT_FILE, None)
    if parks is None:
        print(f"❌  {INPUT_FILE} not found. Run fetch_parks.py first.")
        sys.exit(1)
    if isinstance(parks, dict):
        parks = parks.get("elements", [])

    print(f"📦  Loaded {len(parks)} parks from {INPUT_FILE}")

    cache = load_json(CACHE_FILE, {})
    print(f"💾  Cache: {len(cache)} parks already done\n")

    to_process = [p for p in parks if p.get("id") and p["id"] not in cache]
    skipped    = len(parks) - len(to_process)

    print(f"⏭️   Skipping {skipped} (already cached)")
    print(f"🔍  Fetching {len(to_process)} parks from Foursquare")
    if to_process:
        est = len(to_process) * DELAY * 4
        print(f"⏱️   Est. time: ~{int(est)}s ({int(est/60)}min)\n")

    found = notfound = 0

    for i, park in enumerate(to_process):
        park_id   = park["id"]
        name      = park.get("name", "Unknown")
        lat, lng  = park.get("lat"), park.get("lng")

        print(f"  [{i+1}/{len(to_process)}] {name[:50]:<50}", end="", flush=True)

        fsq_id, fsq_name = search_place(lat, lng, name)

        if not fsq_id:
            notfound += 1
            print(" ✗ not on Foursquare")
            cache[park_id] = {"fsq_id": None, "fsq_fetched_at": datetime.utcnow().isoformat(), "_not_found": True}
            save_json(CACHE_FILE, cache)
            time.sleep(DELAY)
            continue

        found += 1
        time.sleep(DELAY)

        details = get_details(fsq_id)
        time.sleep(DELAY)
        photos  = get_photos(fsq_id)
        details["fsq_photos"] = photos
        time.sleep(DELAY)
        tips    = get_tips(fsq_id)
        details["fsq_tips"] = tips

        cache[park_id] = details
        save_json(CACHE_FILE, cache)  # ← saved after every park

        r      = details.get("fsq_rating") or "—"
        np     = len(photos)
        nt     = len(tips)
        nout   = (fsq_name or "")[:20]
        print(f" ✓  ⭐{r}/5  📸{np}  💬{nt}  \"{nout}\"")

        time.sleep(DELAY)

    print(f"\n  ✅ Found: {found}  ✗ Not found: {notfound}")
    print(f"  Cache saved → {CACHE_FILE}\n")

    # Build output
    enriched     = []
    match_count  = total_photos = total_tips = 0
    no_match     = 0

    for park in parks:
        fsq = cache.get(park.get("id",""), {})
        if fsq.get("_not_found") or not fsq.get("fsq_id"):
            no_match += 1
            enriched.append(park)
        else:
            match_count  += 1
            total_photos += len(fsq.get("fsq_photos",[]))
            total_tips   += len(fsq.get("fsq_tips",[]))
            enriched.append(merge(park, fsq))

    save_json(OUTPUT_FILE, enriched)

    print(f"📊  Results:")
    print(f"    ✅  {match_count} parks enriched with Foursquare data")
    print(f"    ✗   {no_match} parks not found on Foursquare (kept as-is)")
    print(f"    📸  {total_photos} photos")
    print(f"    💬  {total_tips} tips / reviews")
    print(f"\n💾  Output saved → {OUTPUT_FILE}")
    print(f"🔒  Cache saved  → {CACHE_FILE}  (never delete this!)")
    print(f"\n✅  Done! Run:  mv {OUTPUT_FILE} parks.json\n")


if __name__ == "__main__":
    main()
