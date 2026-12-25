"""Cache water and green areas around the demo city from OpenStreetMap (ODbL), for offline use."""
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config  # noqa: E402

SERVERS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
D_LAT, D_LON, STEP_M = 0.06, 0.07, 40


def densify(geom):
    out = []
    for a, b in zip(geom, geom[1:]):
        d = math.hypot(b["lat"] - a["lat"], b["lon"] - a["lon"]) * 111_320
        n = max(1, int(d / STEP_M))
        out += [
            (round(a["lat"] + (b["lat"] - a["lat"]) * k / n, 5), round(a["lon"] + (b["lon"] - a["lon"]) * k / n, 5))
            for k in range(n)
        ]
    return out


def main():
    s, n = config.CITY_LAT - D_LAT, config.CITY_LAT + D_LAT
    w, e = config.CITY_LON - D_LON, config.CITY_LON + D_LON
    box = f"({s},{w},{n},{e})"
    q = f"""[out:json][timeout:60];(
      way[natural=coastline]{box};way[waterway~"^(river|stream)$"]{box};
      way[natural=water]{box};relation[natural=water]{box};
      way[leisure~"^(park|nature_reserve)$"]{box};relation[leisure~"^(park|nature_reserve)$"]{box};
      way[landuse=forest]{box};relation[landuse=forest]{box};way[natural=wood]{box};
    );out geom;"""
    body = urllib.parse.urlencode({"data": q}).encode()
    for url in SERVERS * 3:
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": "osm-nature-cache/1.0"})
            data = json.load(urllib.request.urlopen(req, timeout=90))
            break
        except (OSError, ValueError) as err:  # these free servers often fail for a moment
            print(url, err)
            time.sleep(15)
    else:
        sys.exit("No OpenStreetMap server answered. Try again later.")
    points = {"water": set(), "green": set()}
    for el in data["elements"]:
        t = el["tags"]
        kind = "water" if t.get("natural") in ("water", "coastline") or "waterway" in t else "green"
        for g in [el.get("geometry")] + [m.get("geometry") for m in el.get("members", [])]:
            if g:
                points[kind].update(p for p in densify([x for x in g if x]) if s <= p[0] <= n and w <= p[1] <= e)
    points = {k: sorted(v) for k, v in points.items()}
    assert points["water"] or points["green"], "nothing found"
    config.NATURE.write_text(
        json.dumps({"source": "OpenStreetMap contributors, ODbL", "city": config.CITY, "points": points}, separators=(",", ":"))
    )
    print({k: len(v) for k, v in points.items()}, config.NATURE.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
