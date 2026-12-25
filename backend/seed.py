"""Add simulated reports to a separate test database. They are labeled 'simulated' everywhere in the app.

It refuses to touch the normal database, so real reports are never mixed with invented ones.
Run: HOUMTI_DATA=data/demo python backend/seed.py     (start the server with the same variable)
"""
import os
import random
import sys
import time

from app import config, db, places
from app.risk import amount_of

N = 18  # in the streets
STOPS = 5  # per transport company


def main():
    if not os.getenv("HOUMTI_DATA"):
        sys.exit("Set HOUMTI_DATA to another folder first, for example data/demo. Your real reports stay untouched.")
    rnd = random.Random(7)
    with db.connect() as con:
        con.execute("DELETE FROM reports WHERE simulated=1")
        near = [p for p in places.STOPS if abs(p["lat"] - config.CITY_LAT) < 0.03 and abs(p["lon"] - config.CITY_LON) < 0.03]
        stops = [s for c in ("tram", "bus") for s in rnd.sample([p for p in near if p["company"] == c], STOPS)]
        for k in range(N + len(stops)):
            stop = stops[k - N] if k >= N else None
            found = []
            for _ in range(rnd.randint(1, 3)):
                w, h = rnd.uniform(0.15, 0.5), rnd.uniform(0.1, 0.4)
                label = rnd.choice(["garbage", "garbage", "overflow"])
                found.append({"label": label, "detail": label, "conf": 0.0, "box": [0.1, 0.1, w, h]})
            created = time.time() - rnd.uniform(1, 90) * 3600
            done = k % 6 == 5
            db.insert(
                con, created=created, lat=stop["lat"] if stop else config.CITY_LAT + rnd.uniform(-0.028, 0.012),
                lon=stop["lon"] if stop else config.CITY_LON + rnd.uniform(-0.03, 0.02),
                company=stop["company"] if stop else "city", place=stop["id"] if stop else None, status="cleaned" if done else "open",
                hazard=int(k % 9 == 4), note="", reporter="", photo=None, detections=found,
                amount=amount_of(found), simulated=1, closed=min(time.time(), created + 8 * 3600) if done else None,
            )
    print(f"{N + len(stops)} simulated reports added")


if __name__ == "__main__":
    main()
