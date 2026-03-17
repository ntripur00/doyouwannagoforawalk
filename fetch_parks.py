"""
fetch_parks.py  —  Dog park fetcher for the entire United States
────────────────────────────────────────────────────────────────────
Queries OpenStreetMap Overpass API city by city across all 50 states.
Deduplicates across overlapping cities and saves one clean parks.json.

USAGE:
  pip3 install requests
  python3 fetch_parks.py              # normal run (skips cached cities)
  python3 fetch_parks.py --fresh      # ignore cache, re-fetch everything
  python3 fetch_parks.py --days 30    # re-fetch cities cached more than 30 days ago
  python3 fetch_parks.py --state TX   # only fetch one state
  python3 fetch_parks.py --list       # show all cities and exit

CACHE BEHAVIOUR:
  - Each city is saved to city_cache/StateName_CityName.json
  - Default cache age: 60 days (configurable with --days)
  - Delete city_cache/ entirely to start fresh
  - Use --fresh to force re-fetch without deleting files

OUTPUT:
  parks.json   ← drop this next to index.html
"""

import requests, json, os, time, sys, argparse
from datetime import datetime, timedelta
from pathlib import Path

# ── CONFIG ────────────────────────────────────────────────────────
OUTPUT_FILE    = "parks.json"
CACHE_DIR      = Path("city_cache")
RADIUS_M       = 35000          # 35km radius per city (overlap is fine, dedup handles it)
DELAY_CITY     = 2.5            # seconds between Overpass calls
DELAY_GEOCODE  = 1.0            # seconds between Nominatim calls
TIMEOUT        = 55             # seconds per Overpass request
DEFAULT_MAX_AGE_DAYS = 60       # re-fetch cities older than this

OVERPASS_URL   = "https://overpass-api.de/api/interpreter"
NOMINATIM_URL  = "https://nominatim.openstreetmap.org/search"

# ── FULL US CITY LIST ─────────────────────────────────────────────
# Format: (state_abbr, display_name, nominatim_query)
# ~260 cities covering all 50 states + DC
# Chosen to ensure full geographic coverage with RADIUS_M overlap

CITIES = [
  # Alabama
  ("AL","Birmingham","Birmingham, Alabama, USA"),
  ("AL","Montgomery","Montgomery, Alabama, USA"),
  ("AL","Huntsville","Huntsville, Alabama, USA"),
  ("AL","Mobile","Mobile, Alabama, USA"),
  # Alaska
  ("AK","Anchorage","Anchorage, Alaska, USA"),
  ("AK","Fairbanks","Fairbanks, Alaska, USA"),
  ("AK","Juneau","Juneau, Alaska, USA"),
  # Arizona
  ("AZ","Phoenix","Phoenix, Arizona, USA"),
  ("AZ","Tucson","Tucson, Arizona, USA"),
  ("AZ","Mesa","Mesa, Arizona, USA"),
  ("AZ","Scottsdale","Scottsdale, Arizona, USA"),
  ("AZ","Flagstaff","Flagstaff, Arizona, USA"),
  # Arkansas
  ("AR","Little Rock","Little Rock, Arkansas, USA"),
  ("AR","Fayetteville","Fayetteville, Arkansas, USA"),
  ("AR","Fort Smith","Fort Smith, Arkansas, USA"),
  # California
  ("CA","Los Angeles","Los Angeles, California, USA"),
  ("CA","San Diego","San Diego, California, USA"),
  ("CA","San Francisco","San Francisco, California, USA"),
  ("CA","San Jose","San Jose, California, USA"),
  ("CA","Sacramento","Sacramento, California, USA"),
  ("CA","Oakland","Oakland, California, USA"),
  ("CA","Fresno","Fresno, California, USA"),
  ("CA","Long Beach","Long Beach, California, USA"),
  ("CA","Santa Ana","Santa Ana, California, USA"),
  ("CA","Bakersfield","Bakersfield, California, USA"),
  ("CA","Anaheim","Anaheim, California, USA"),
  ("CA","Riverside","Riverside, California, USA"),
  ("CA","Santa Barbara","Santa Barbara, California, USA"),
  ("CA","Monterey","Monterey, California, USA"),
  # Colorado
  ("CO","Denver","Denver, Colorado, USA"),
  ("CO","Colorado Springs","Colorado Springs, Colorado, USA"),
  ("CO","Boulder","Boulder, Colorado, USA"),
  ("CO","Fort Collins","Fort Collins, Colorado, USA"),
  ("CO","Aurora","Aurora, Colorado, USA"),
  # Connecticut
  ("CT","Hartford","Hartford, Connecticut, USA"),
  ("CT","New Haven","New Haven, Connecticut, USA"),
  ("CT","Stamford","Stamford, Connecticut, USA"),
  ("CT","Bridgeport","Bridgeport, Connecticut, USA"),
  # Delaware
  ("DE","Wilmington","Wilmington, Delaware, USA"),
  ("DE","Dover","Dover, Delaware, USA"),
  # Florida
  ("FL","Jacksonville","Jacksonville, Florida, USA"),
  ("FL","Miami","Miami, Florida, USA"),
  ("FL","Tampa","Tampa, Florida, USA"),
  ("FL","Orlando","Orlando, Florida, USA"),
  ("FL","St. Petersburg","St. Petersburg, Florida, USA"),
  ("FL","Tallahassee","Tallahassee, Florida, USA"),
  ("FL","Fort Lauderdale","Fort Lauderdale, Florida, USA"),
  ("FL","Cape Coral","Cape Coral, Florida, USA"),
  ("FL","Gainesville","Gainesville, Florida, USA"),
  ("FL","Sarasota","Sarasota, Florida, USA"),
  ("FL","Pensacola","Pensacola, Florida, USA"),
  ("FL","Naples","Naples, Florida, USA"),
  # Georgia
  ("GA","Atlanta","Atlanta, Georgia, USA"),
  ("GA","Savannah","Savannah, Georgia, USA"),
  ("GA","Augusta","Augusta, Georgia, USA"),
  ("GA","Columbus","Columbus, Georgia, USA"),
  ("GA","Athens","Athens, Georgia, USA"),
  # Hawaii
  ("HI","Honolulu","Honolulu, Hawaii, USA"),
  ("HI","Hilo","Hilo, Hawaii, USA"),
  # Idaho
  ("ID","Boise","Boise, Idaho, USA"),
  ("ID","Idaho Falls","Idaho Falls, Idaho, USA"),
  ("ID","Nampa","Nampa, Idaho, USA"),
  # Illinois
  ("IL","Chicago","Chicago, Illinois, USA"),
  ("IL","Aurora","Aurora, Illinois, USA"),
  ("IL","Rockford","Rockford, Illinois, USA"),
  ("IL","Springfield","Springfield, Illinois, USA"),
  ("IL","Peoria","Peoria, Illinois, USA"),
  ("IL","Champaign","Champaign, Illinois, USA"),
  # Indiana
  ("IN","Indianapolis","Indianapolis, Indiana, USA"),
  ("IN","Fort Wayne","Fort Wayne, Indiana, USA"),
  ("IN","Evansville","Evansville, Indiana, USA"),
  ("IN","South Bend","South Bend, Indiana, USA"),
  # Iowa
  ("IA","Des Moines","Des Moines, Iowa, USA"),
  ("IA","Cedar Rapids","Cedar Rapids, Iowa, USA"),
  ("IA","Iowa City","Iowa City, Iowa, USA"),
  # Kansas
  ("KS","Wichita","Wichita, Kansas, USA"),
  ("KS","Overland Park","Overland Park, Kansas, USA"),
  ("KS","Kansas City","Kansas City, Kansas, USA"),
  ("KS","Topeka","Topeka, Kansas, USA"),
  # Kentucky
  ("KY","Louisville","Louisville, Kentucky, USA"),
  ("KY","Lexington","Lexington, Kentucky, USA"),
  ("KY","Bowling Green","Bowling Green, Kentucky, USA"),
  # Louisiana
  ("LA","New Orleans","New Orleans, Louisiana, USA"),
  ("LA","Baton Rouge","Baton Rouge, Louisiana, USA"),
  ("LA","Shreveport","Shreveport, Louisiana, USA"),
  ("LA","Lafayette","Lafayette, Louisiana, USA"),
  # Maine
  ("ME","Portland","Portland, Maine, USA"),
  ("ME","Bangor","Bangor, Maine, USA"),
  # Maryland
  ("MD","Baltimore","Baltimore, Maryland, USA"),
  ("MD","Annapolis","Annapolis, Maryland, USA"),
  ("MD","Frederick","Frederick, Maryland, USA"),
  ("MD","Rockville","Rockville, Maryland, USA"),
  # Massachusetts
  ("MA","Boston","Boston, Massachusetts, USA"),
  ("MA","Worcester","Worcester, Massachusetts, USA"),
  ("MA","Springfield","Springfield, Massachusetts, USA"),
  ("MA","Cambridge","Cambridge, Massachusetts, USA"),
  ("MA","Lowell","Lowell, Massachusetts, USA"),
  # Michigan
  ("MI","Detroit","Detroit, Michigan, USA"),
  ("MI","Grand Rapids","Grand Rapids, Michigan, USA"),
  ("MI","Ann Arbor","Ann Arbor, Michigan, USA"),
  ("MI","Lansing","Lansing, Michigan, USA"),
  ("MI","Flint","Flint, Michigan, USA"),
  ("MI","Kalamazoo","Kalamazoo, Michigan, USA"),
  # Minnesota
  ("MN","Minneapolis","Minneapolis, Minnesota, USA"),
  ("MN","St. Paul","St. Paul, Minnesota, USA"),
  ("MN","Rochester","Rochester, Minnesota, USA"),
  ("MN","Duluth","Duluth, Minnesota, USA"),
  # Mississippi
  ("MS","Jackson","Jackson, Mississippi, USA"),
  ("MS","Gulfport","Gulfport, Mississippi, USA"),
  ("MS","Hattiesburg","Hattiesburg, Mississippi, USA"),
  # Missouri
  ("MO","Kansas City","Kansas City, Missouri, USA"),
  ("MO","St. Louis","St. Louis, Missouri, USA"),
  ("MO","Springfield","Springfield, Missouri, USA"),
  ("MO","Columbia","Columbia, Missouri, USA"),
  # Montana
  ("MT","Billings","Billings, Montana, USA"),
  ("MT","Missoula","Missoula, Montana, USA"),
  ("MT","Bozeman","Bozeman, Montana, USA"),
  ("MT","Great Falls","Great Falls, Montana, USA"),
  # Nebraska
  ("NE","Omaha","Omaha, Nebraska, USA"),
  ("NE","Lincoln","Lincoln, Nebraska, USA"),
  # Nevada
  ("NV","Las Vegas","Las Vegas, Nevada, USA"),
  ("NV","Henderson","Henderson, Nevada, USA"),
  ("NV","Reno","Reno, Nevada, USA"),
  # New Hampshire
  ("NH","Manchester","Manchester, New Hampshire, USA"),
  ("NH","Concord","Concord, New Hampshire, USA"),
  ("NH","Nashua","Nashua, New Hampshire, USA"),
  # New Jersey
  ("NJ","Newark","Newark, New Jersey, USA"),
  ("NJ","Jersey City","Jersey City, New Jersey, USA"),
  ("NJ","Trenton","Trenton, New Jersey, USA"),
  ("NJ","Camden","Camden, New Jersey, USA"),
  ("NJ","Atlantic City","Atlantic City, New Jersey, USA"),
  # New Mexico
  ("NM","Albuquerque","Albuquerque, New Mexico, USA"),
  ("NM","Santa Fe","Santa Fe, New Mexico, USA"),
  ("NM","Las Cruces","Las Cruces, New Mexico, USA"),
  # New York
  ("NY","New York City","New York City, New York, USA"),
  ("NY","Buffalo","Buffalo, New York, USA"),
  ("NY","Rochester","Rochester, New York, USA"),
  ("NY","Albany","Albany, New York, USA"),
  ("NY","Syracuse","Syracuse, New York, USA"),
  ("NY","Yonkers","Yonkers, New York, USA"),
  # North Carolina
  ("NC","Charlotte","Charlotte, North Carolina, USA"),
  ("NC","Raleigh","Raleigh, North Carolina, USA"),
  ("NC","Durham","Durham, North Carolina, USA"),
  ("NC","Greensboro","Greensboro, North Carolina, USA"),
  ("NC","Winston-Salem","Winston-Salem, North Carolina, USA"),
  ("NC","Asheville","Asheville, North Carolina, USA"),
  ("NC","Wilmington","Wilmington, North Carolina, USA"),
  ("NC","Fayetteville","Fayetteville, North Carolina, USA"),
  # North Dakota
  ("ND","Fargo","Fargo, North Dakota, USA"),
  ("ND","Bismarck","Bismarck, North Dakota, USA"),
  # Ohio
  ("OH","Columbus","Columbus, Ohio, USA"),
  ("OH","Cleveland","Cleveland, Ohio, USA"),
  ("OH","Cincinnati","Cincinnati, Ohio, USA"),
  ("OH","Toledo","Toledo, Ohio, USA"),
  ("OH","Akron","Akron, Ohio, USA"),
  ("OH","Dayton","Dayton, Ohio, USA"),
  # Oklahoma
  ("OK","Oklahoma City","Oklahoma City, Oklahoma, USA"),
  ("OK","Tulsa","Tulsa, Oklahoma, USA"),
  ("OK","Norman","Norman, Oklahoma, USA"),
  # Oregon
  ("OR","Portland","Portland, Oregon, USA"),
  ("OR","Salem","Salem, Oregon, USA"),
  ("OR","Eugene","Eugene, Oregon, USA"),
  ("OR","Bend","Bend, Oregon, USA"),
  # Pennsylvania
  ("PA","Philadelphia","Philadelphia, Pennsylvania, USA"),
  ("PA","Pittsburgh","Pittsburgh, Pennsylvania, USA"),
  ("PA","Allentown","Allentown, Pennsylvania, USA"),
  ("PA","Erie","Erie, Pennsylvania, USA"),
  ("PA","Harrisburg","Harrisburg, Pennsylvania, USA"),
  ("PA","Scranton","Scranton, Pennsylvania, USA"),
  # Rhode Island
  ("RI","Providence","Providence, Rhode Island, USA"),
  # South Carolina
  ("SC","Columbia","Columbia, South Carolina, USA"),
  ("SC","Charleston","Charleston, South Carolina, USA"),
  ("SC","Greenville","Greenville, South Carolina, USA"),
  ("SC","Myrtle Beach","Myrtle Beach, South Carolina, USA"),
  # South Dakota
  ("SD","Sioux Falls","Sioux Falls, South Dakota, USA"),
  ("SD","Rapid City","Rapid City, South Dakota, USA"),
  # Tennessee
  ("TN","Nashville","Nashville, Tennessee, USA"),
  ("TN","Memphis","Memphis, Tennessee, USA"),
  ("TN","Knoxville","Knoxville, Tennessee, USA"),
  ("TN","Chattanooga","Chattanooga, Tennessee, USA"),
  # Texas
  ("TX","Houston","Houston, Texas, USA"),
  ("TX","San Antonio","San Antonio, Texas, USA"),
  ("TX","Dallas","Dallas, Texas, USA"),
  ("TX","Austin","Austin, Texas, USA"),
  ("TX","Fort Worth","Fort Worth, Texas, USA"),
  ("TX","El Paso","El Paso, Texas, USA"),
  ("TX","Arlington","Arlington, Texas, USA"),
  ("TX","Corpus Christi","Corpus Christi, Texas, USA"),
  ("TX","Plano","Plano, Texas, USA"),
  ("TX","Lubbock","Lubbock, Texas, USA"),
  ("TX","Amarillo","Amarillo, Texas, USA"),
  ("TX","Laredo","Laredo, Texas, USA"),
  # Utah
  ("UT","Salt Lake City","Salt Lake City, Utah, USA"),
  ("UT","Provo","Provo, Utah, USA"),
  ("UT","Ogden","Ogden, Utah, USA"),
  ("UT","St. George","St. George, Utah, USA"),
  # Vermont
  ("VT","Burlington","Burlington, Vermont, USA"),
  # Virginia
  ("VA","Virginia Beach","Virginia Beach, Virginia, USA"),
  ("VA","Norfolk","Norfolk, Virginia, USA"),
  ("VA","Chesapeake","Chesapeake, Virginia, USA"),
  ("VA","Richmond","Richmond, Virginia, USA"),
  ("VA","Arlington","Arlington, Virginia, USA"),
  ("VA","Alexandria","Alexandria, Virginia, USA"),
  ("VA","Roanoke","Roanoke, Virginia, USA"),
  # Washington
  ("WA","Seattle","Seattle, Washington, USA"),
  ("WA","Spokane","Spokane, Washington, USA"),
  ("WA","Tacoma","Tacoma, Washington, USA"),
  ("WA","Vancouver","Vancouver, Washington, USA"),
  ("WA","Bellevue","Bellevue, Washington, USA"),
  # Washington DC
  ("DC","Washington DC","Washington, DC, USA"),
  # West Virginia
  ("WV","Charleston","Charleston, West Virginia, USA"),
  ("WV","Huntington","Huntington, West Virginia, USA"),
  # Wisconsin
  ("WI","Milwaukee","Milwaukee, Wisconsin, USA"),
  ("WI","Madison","Madison, Wisconsin, USA"),
  ("WI","Green Bay","Green Bay, Wisconsin, USA"),
  # Wyoming
  ("WY","Cheyenne","Cheyenne, Wyoming, USA"),
  ("WY","Casper","Casper, Wyoming, USA"),
]


# ── HELPERS ───────────────────────────────────────────────────────

def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except: return default

def save_json(path, data):
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)

def cache_age_days(path):
    """Return age of cache file in days, or 9999 if not exists."""
    try:
        mtime = os.path.getmtime(path)
        age = (datetime.now().timestamp() - mtime) / 86400
        return age
    except: return 9999


# ── NORMALIZE ─────────────────────────────────────────────────────

def ynu(val):
    if val is None: return "unknown"
    v = str(val).lower().strip()
    if v in ("yes","true","1","designated","allowed","permitted","official"): return "yes"
    if v in ("no","false","0","prohibited","not_allowed","forbidden"):        return "no"
    return "unknown"

def yn_any(tags, *keys):
    for k in keys:
        r = ynu(tags.get(k))
        if r in ("yes","no"): return r
    return "unknown"

def extract(el):
    t    = el.get("tags", {})
    plat = el.get("lat") or el.get("center", {}).get("lat")
    plng = el.get("lon") or el.get("center", {}).get("lon")
    if not plat or not plng: return None

    off_leash = yn_any(t, "dog:off_lead","dog:unleashed","dog:offleash","leash_free","dog")
    if off_leash == "unknown" and t.get("leisure") == "dog_park":
        off_leash = "yes"

    return {
        "id":           f"{el['type']}/{el['id']}",
        "osm_id":       el["id"],
        "osm_type":     el["type"],
        "name":         t.get("name") or t.get("official_name") or "Unnamed Dog Park",
        "lat":          plat,
        "lng":          plng,
        "address":      ", ".join(filter(None, [
                            t.get("addr:housenumber"), t.get("addr:street"),
                            t.get("addr:city"), t.get("addr:state"), t.get("addr:postcode")
                        ])),
        "website":       t.get("website",""),
        "phone":         t.get("phone",""),
        "opening_hours": t.get("opening_hours",""),
        "operator":      t.get("operator",""),
        "surface":       t.get("surface",""),
        "description":   t.get("description") or t.get("note",""),
        "fee":           ynu(t.get("fee")),
        "wheelchair":    ynu(t.get("wheelchair")),
        "amenities": {
            "off_leash":         off_leash,
            "fenced":            yn_any(t, "fence","fenced","enclosed"),
            "water":             yn_any(t, "drinking_water","dog:drinking_water","water"),
            "poop_bags":         yn_any(t, "dog_toilet","dog:toilet","waste_basket","dog_waste"),
            "small_dog_area":    yn_any(t, "dog:small","small_dog","small_dogs"),
            "large_dog_area":    yn_any(t, "dog:large","large_dog","large_dogs"),
            "agility_equipment": yn_any(t, "agility","dog:agility","exercise_equipment","dog_playground"),
            "parking":           yn_any(t, "parking"),
            "lit":               yn_any(t, "lit","lighting"),
            "benches":           yn_any(t, "bench","benches","seating"),
            "shade":             yn_any(t, "shade","trees"),
            "shelter":           yn_any(t, "shelter","covered"),
            "wheelchair":        ynu(t.get("wheelchair")),
        },
        "_raw_tags": t,
    }


# ── GEOCODE ───────────────────────────────────────────────────────

def geocode(query):
    try:
        r = requests.get(NOMINATIM_URL,
            params={"q": query, "format": "json", "limit": 1},
            headers={"User-Agent": "doyouwannagoforawalk/1.0"},
            timeout=15)
        data = r.json()
        if data:
            return float(data[0]["lat"]), float(data[0]["lon"])
    except Exception as e:
        print(f" [geocode err: {e}]", end="")
    return None, None


# ── OVERPASS ──────────────────────────────────────────────────────

def fetch_city(lat, lng):
    query = f"""[out:json][timeout:50];
(
  node["leisure"="dog_park"](around:{RADIUS_M},{lat},{lng});
  way["leisure"="dog_park"](around:{RADIUS_M},{lat},{lng});
  relation["leisure"="dog_park"](around:{RADIUS_M},{lat},{lng});
  node["dog"="unleashed"](around:{RADIUS_M},{lat},{lng});
  way["dog"="unleashed"](around:{RADIUS_M},{lat},{lng});
);
out center tags;"""

    for attempt in range(3):
        try:
            r = requests.post(OVERPASS_URL, data=query, timeout=TIMEOUT)
            if r.status_code == 429:
                wait = 60
                print(f"\n  ⏳ Rate limited — waiting {wait}s", end="", flush=True)
                time.sleep(wait)
                continue
            return r.json().get("elements", [])
        except requests.exceptions.Timeout:
            if attempt < 2:
                print(f" [timeout, retry {attempt+2}]", end="", flush=True)
                time.sleep(6)
            else:
                return []
        except Exception as e:
            print(f" [err: {e}]", end="")
            return []
    return []

def fetch_city_safe(lat, lng, city_name):
    """Fetch with extra retry on empty/bad JSON response."""
    for attempt in range(4):
        results = fetch_city(lat, lng)
        if results is not None and len(results) > 0:
            return results
        if attempt < 3:
            wait = [5, 15, 30][attempt]
            print(f" [empty response, wait {wait}s retry {attempt+2}]", end="", flush=True)
            time.sleep(wait)
    return []


# ── MAIN ──────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Fetch US dog parks from OpenStreetMap")
    parser.add_argument("--fresh",  action="store_true", help="Ignore all cache, re-fetch everything")
    parser.add_argument("--days",   type=int, default=DEFAULT_MAX_AGE_DAYS, help="Re-fetch cities cached more than N days ago (default: 60)")
    parser.add_argument("--state",  type=str, default=None, help="Only fetch one state (e.g. --state TX)")
    parser.add_argument("--list",   action="store_true", help="List all cities and exit")
    args = parser.parse_args()

    cities = CITIES
    if args.state:
        cities = [c for c in CITIES if c[0].upper() == args.state.upper()]
        if not cities:
            print(f"Unknown state: {args.state}")
            sys.exit(1)

    if args.list:
        for state, city, _ in sorted(cities, key=lambda x: (x[0], x[1])):
            print(f"  {state}  {city}")
        print(f"\n{len(cities)} cities total")
        return

    CACHE_DIR.mkdir(exist_ok=True)

    print(f"🐾  US Dog Park Fetcher")
    print(f"📍  {len(cities)} cities to check")
    print(f"🔄  Re-fetch if cache older than {args.days} days")
    if args.fresh: print(f"⚡  --fresh: ignoring all cache")
    print()

    all_parks = {}  # id → park (global dedup)
    stats = {"fetched":0, "skipped":0, "failed":0, "parks_new":0}

    for i, (state, city_name, city_query) in enumerate(cities):
        cache_key  = f"{state}_{city_name.replace(' ','_').replace('.','').replace('/','')}"
        cache_file = CACHE_DIR / f"{cache_key}.json"
        age_days   = cache_age_days(cache_file)
        needs_fetch = args.fresh or age_days > args.days

        prefix = f"  [{i+1:3d}/{len(cities)}] {state} · {city_name:<22}"
        print(prefix, end="", flush=True)

        if not needs_fetch:
            # Load from cache
            cached = load_json(cache_file, [])
            for p in cached:
                all_parks[p["id"]] = p
            stats["skipped"] += 1
            print(f" ✓ cached {int(age_days)}d ago ({len(cached)} parks)")
            continue

        # Geocode
        lat, lng = geocode(city_query)
        if not lat:
            stats["failed"] += 1
            print(f" ✗ geocode failed")
            time.sleep(DELAY_GEOCODE)
            continue
        time.sleep(DELAY_GEOCODE)

        # Fetch
        elements = fetch_city_safe(lat, lng, city_name)
        parks = []
        seen  = set()
        for el in elements:
            uid = f"{el['type']}/{el['id']}"
            if uid in seen: continue
            seen.add(uid)
            p = extract(el)
            if p:
                parks.append(p)
                all_parks[p["id"]] = p

        if parks or len(elements) == 0:
            # Only cache if we got a real response (even if 0 parks in area)
            # Don't cache if elements were returned but none extracted (likely a transient error)
            save_json(cache_file, parks)
            cached_str = "(saved)"
        else:
            cached_str = "(NOT cached — will retry next run)"
        stats["fetched"]   += 1
        stats["parks_new"] += len(parks)
        print(f" → {len(parks)} parks  {cached_str}")
        time.sleep(DELAY_CITY)

    # Build output
    final = sorted(all_parks.values(), key=lambda p: p["name"])
    save_json(OUTPUT_FILE, final)

    print(f"\n{'─'*55}")
    print(f"✅  Done!")
    print(f"   Cities re-fetched:    {stats['fetched']}")
    print(f"   Cities from cache:    {stats['skipped']}")
    print(f"   Failed (geocode):     {stats['failed']}")
    print(f"   Total unique parks:   {len(final)}")
    print(f"\n💾  Saved → {OUTPUT_FILE}")
    print(f"   Put this file next to index.html\n")

    # Top 15 states by park count
    from collections import Counter
    state_counts = Counter()
    for state, city, _ in cities:
        cf = CACHE_DIR / f"{state}_{city.replace(' ','_').replace('.','').replace('/','')}.json"
        data = load_json(cf, [])
        # count unique parks
    # Simpler: just summarize by state abbr from all_parks
    print("Top states by park count:")
    state_map = {}
    for state, city, _ in cities:
        cf = CACHE_DIR / f"{state}_{city.replace(' ','_').replace('.','').replace('/','')}.json"
        parks_in_city = load_json(cf, [])
        state_map[state] = state_map.get(state, set())
        for p in parks_in_city:
            state_map[state].add(p["id"])
    ranked = sorted(state_map.items(), key=lambda x: -len(x[1]))
    for st, ids in ranked[:15]:
        print(f"   {st}  {len(ids)} parks")


if __name__ == "__main__":
    main()
