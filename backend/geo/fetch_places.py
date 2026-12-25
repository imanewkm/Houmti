"""Cache the tram and bus stops of Casablanca from OpenStreetMap (ODbL), for offline use.

Run: python backend/geo/fetch_places.py            (or pass a saved Overpass "elements" JSON file)
"""
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config  # noqa: E402
from app.geo import distance_m  # noqa: E402

SERVERS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
BOX = "(33.48,-7.72,33.65,-7.45)"
QUERY = f"[out:json][timeout:60];(node[railway=tram_stop]{BOX};node[highway=bus_stop]{BOX};);out;"
SAME_STOP_M = 150  # the two platforms of one stop share a name and one QR code


def download():
    body = urllib.parse.urlencode({"data": QUERY}).encode()
    for url in SERVERS * 4:
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": "osm-nature-cache/1.0"})
            return json.load(urllib.request.urlopen(req, timeout=90))["elements"]
        except (OSError, ValueError) as err:  # these free servers often fail for a moment
            print(url, err)
            time.sleep(15)
    sys.exit("No OpenStreetMap server answered. Try again later.")


def slug(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:40]


def main():
    elements = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")) if len(sys.argv) > 1 else download()
    groups = []
    for e in sorted(elements, key=lambda e: e["id"]):
        t = e["tags"]
        name = t.get("name:fr") or t.get("name")
        if t.get("railway") == "tram_stop":
            company = "tram"
        elif t.get("network") == "Casabus" or "Alsa" in t.get("operator", ""):
            company = "bus"
        else:
            continue  # other or unknown operators
        if not name or not slug(name):
            continue
        for g in groups:
            if g["company"] == company and g["name"].lower() == name.lower() and distance_m(g["points"][0][0], g["points"][0][1], e["lat"], e["lon"]) < SAME_STOP_M:
                g["points"].append([e["lat"], e["lon"]])
                break
        else:
            groups.append({"company": company, "name": name, "points": [[e["lat"], e["lon"]]]})
    used, places = set(), []
    for g in groups:
        base = key = f"{g['company']}-{slug(g['name'])}"
        n = 2
        while key in used:
            key, n = f"{base}-{n}", n + 1
        used.add(key)
        places.append({"id": key, **g})
    out = {"source": "OpenStreetMap contributors, ODbL", "places": places}
    config.PLACES.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print({c: sum(p["company"] == c for p in places) for c in ("tram", "bus")}, config.PLACES.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
