"""The trucks of each company: where they are, and which one is sent to which report.

A new report gets the closest free truck. When only one truck is free and several reports wait,
the trained policy (ml/routing) chooses its next stop. A truck is free again when its place is
clean, never just because it arrived. `decide` is also what ml/routing/dispatch.py measures.
"""
import hashlib
import hmac
import secrets
import time

from . import config, live, routing

LOST_MINUTES = 30  # an older position is not trusted, so that truck is not sent
ARRIVED_KM = 0.08
MOCK_SPEED = 10  # mock trucks drive this many times faster, so a demo does not take an hour
MOCK_STARTS = {
    "city": [(33.5890, -7.6030), (33.5480, -7.6380)],
    "tram": [(33.5830, -7.5900), (33.5560, -7.6560)],
    "bus": [(33.5760, -7.6280), (33.5520, -7.5980)],
}
MAX_WAITING = 25  # the policy looks at the most urgent ones
DEPOT = {"lat": config.CITY_LAT, "lon": config.CITY_LON}


def fingerprint(key):
    return hashlib.sha256(key.encode()).hexdigest()


def add(con, company, name, lat, lon, mock=False):
    """Returns the truck's id and the key for its GPS device, which is shown only once."""
    key = secrets.token_urlsafe(24)
    rid = con.execute(
        "INSERT INTO trucks (company, name, lat, lon, seen, mock, key) VALUES (?,?,?,?,?,?,?)",
        (company, name, lat, lon, time.time(), int(mock), fingerprint(key)),
    ).lastrowid
    return rid, key


def has_key(truck, key):
    return bool(key) and hmac.compare_digest(fingerprint(key), truck["key"])


def lost(truck, now):
    return not truck["mock"] and now - truck["seen"] > LOST_MINUTES * 60


def decide(city):
    """Which free truck moves now, and where: (truck index, report id or -1 for the depot)."""
    free = [i for i, t in enumerate(city.trucks) if t["ready"] <= city.now]
    waiting = city.pending
    if len(free) > 1 or len(waiting) == 1:
        report = max(waiting, key=lambda j: (j["score"], -j["id"]))
        near = sorted(free, key=lambda i: routing.km(city.trucks[i], report))
        fits = [i for i in near if city.trucks[i]["load"] + report["load"] <= config.TRUCK_CAPACITY_KG]
        return (fits[0], report["id"]) if fits else (near[0], -1)
    city.active = free[0]
    return free[0], live.driver()[1](city)


def picture(trucks, free, waiting, targets, now):
    """The situation right now, in the form the policy was trained on. Times are hours, and now is 2."""
    from ml.routing.simulator import City

    def job(r):
        return {"id": r["id"], "lat": r["lat"], "lon": r["lon"], "score": min(100, r["score"]),
                "load": min(config.TRUCK_CAPACITY_KG, max(1, r["load_kg"])), "release": 2 - min(2, max(0, now - r["created"]) / 3600)}

    city = City({"depot": DEPOT, "trucks": len(trucks), "jobs": [job(r) for r in waiting]})
    city.now = 2.0
    for seat, t in zip(city.trucks, trucks):
        if t["id"] in free:
            seat.update(lat=t["lat"], lon=t["lon"], load=t["load"], ready=0.0)
        else:
            to = targets[t["id"]]
            ready = 2 + routing.km(t, to) / config.TRUCK_SPEED_KMH + config.STOP_MINUTES / 60
            load = 0 if to is DEPOT else min(config.TRUCK_CAPACITY_KG, t["load"] + to["load_kg"])
            seat.update(lat=to["lat"], lon=to["lon"], load=load, ready=ready)
    return city


def drive(t, to, now):
    """A mock truck moves in a straight line towards its target."""
    left, can = routing.km(t, to), config.TRUCK_SPEED_KMH * MOCK_SPEED * max(0, now - t["seen"]) / 3600
    part = 1 if left <= can else can / left
    t["lat"] += (to["lat"] - t["lat"]) * part
    t["lon"] += (to["lon"] - t["lon"]) * part


def reason(t, others, report, only):
    d = f"{routing.km(t, report):.1f} km"
    if only:
        return f"Next stop chosen by the AI among the waiting places, {d} away."
    if not others:
        return f"The only free truck, {d} away."
    o = min(others, key=lambda x: routing.km(x, report))
    return f"Closest free truck, {d} away. {o['name']} was {routing.km(o, report):.1f} km away."


def step(con, company, reports, now=None):
    """Move the mock trucks, free the trucks that are done, then send the free ones."""
    now = now or time.time()
    trucks = [dict(t) for t in con.execute("SELECT * FROM trucks WHERE company=? ORDER BY id", (company,))]
    if not trucks:
        return
    before = [dict(t) for t in trucks]
    here = {r["id"]: r for r in reports}
    for t in trucks:
        target = here.get(t["report_id"]) if t["task"] == "report" else DEPOT if t["task"] == "depot" else None
        if t["mock"]:
            if target:
                drive(t, target, now)
            t["seen"] = now
        if t["task"] == "report" and (not target or target["status"] != "open" or lost(t, now)):
            if target and target["status"] in ("cleaned", "review"):
                t["load"] = min(config.TRUCK_CAPACITY_KG, t["load"] + target["load_kg"])
            t.update(task="", report_id=None, why="")
        elif t["task"] == "depot" and (routing.km(t, DEPOT) <= ARRIVED_KM or lost(t, now)):
            t.update(task="", why="", load=0 if not lost(t, now) else t["load"])

    taken = {t["report_id"] for t in trucks}
    waiting = [r for r in reports if r["status"] == "open" and not r["simulated"] and r["id"] not in taken]
    waiting = sorted(waiting, key=lambda r: -r["score"])[:MAX_WAITING]
    ready = [t for t in trucks if not lost(t, now)]
    free = {t["id"] for t in ready if not t["task"]}
    while free and waiting:
        targets = {t["id"]: here[t["report_id"]] if t["task"] == "report" else DEPOT for t in ready if t["task"]}
        index, action = decide(picture(ready, free, waiting, targets, now))
        t = ready[index]
        if action == -1:
            t.update(task="depot", sent=now, why="Goes to the depot first, to empty the truck.")
        else:
            r = here[action]
            others = [x for x in ready if x["id"] in free and x is not t]
            t.update(task="report", report_id=action, sent=now, why=reason(t, others, r, not others and len(waiting) > 1))
            waiting.remove(r)
        free.discard(t["id"])

    for old, t in zip(before, trucks):
        if t["mock"]:
            con.execute("UPDATE trucks SET lat=?, lon=?, seen=? WHERE id=?", (t["lat"], t["lon"], t["seen"], t["id"]))
        if any(old[k] != t[k] for k in ("task", "report_id", "load")):
            con.execute("UPDATE trucks SET task=?, report_id=?, load=?, sent=?, why=? WHERE id=?",
                        (t["task"], t["report_id"], t["load"], t["sent"], t["why"], t["id"]))


def listing(con, company, now=None):
    now = now or time.time()
    out = []
    for t in con.execute("SELECT * FROM trucks WHERE company=? ORDER BY id", (company,)):
        to = DEPOT if t["task"] == "depot" else con.execute("SELECT lat, lon FROM reports WHERE id=?", (t["report_id"],)).fetchone()
        km = routing.km(t, to) if to else None
        state = ("lost" if lost(t, now) else "free" if not to else "arrived" if km <= ARRIVED_KM else "depot" if t["task"] == "depot" else "driving")
        out.append({
            **{k: t[k] for k in ("id", "name", "lat", "lon", "report_id", "why")}, "mock": bool(t["mock"]), "load_kg": round(t["load"]),
            "seconds_ago": max(0, round(now - t["seen"])), "state": state, "to": to and {"lat": to["lat"], "lon": to["lon"]},
            "km": to and round(km, 1), "eta_min": to and round(km / config.TRUCK_SPEED_KMH * 60),
        })
    return {"trucks": out, "depot": DEPOT, "capacity_kg": config.TRUCK_CAPACITY_KG, "mock_speed": MOCK_SPEED, "lost_minutes": LOST_MINUTES}
