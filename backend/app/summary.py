"""One month of one company, in numbers it can put in a report."""
import calendar
import statistics
import time
from collections import defaultdict

from . import places

URGENT = 60  # the same limit as the red points on the map
LATE_HOURS = 24  # our assumption: urgent waste should not stay longer than a day


def proof(report):
    """Who confirmed that the place is clean."""
    if report["simulated"]:
        return "simulated"
    return "ai" if (report["verification"] or {}).get("result") == "verified" else "person"


def spot(report):
    if report["place_name"]:
        return report["place_name"]
    name = places.nearest_name(report["lat"], report["lon"])
    return f"Street near {name}" if name else "Street"


def month(reports, year, number, now=None):
    now = now or time.time()
    start = time.mktime((year, number, 1, 0, 0, 0, 0, 0, -1))
    end = time.mktime((year + number // 12, number % 12 + 1, 1, 0, 0, 0, 0, 0, -1))
    inside = lambda t: t is not None and start <= t < end
    new = [r for r in reports if inside(r["created"])]
    cleaned = [r for r in reports if r["status"] == "cleaned" and inside(r["closed"])]
    until = min(end, now)
    left = [r for r in reports if r["created"] < until and not (r["closed"] and r["closed"] < until)]

    days = [{"day": d + 1, "reported": 0, "cleaned": 0} for d in range(calendar.monthrange(year, number)[1])]
    for rows, key, field in ((new, "reported", "created"), (cleaned, "cleaned", "closed")):
        for r in rows:
            days[time.localtime(r[field]).tm_mday - 1][key] += 1

    by_place = defaultdict(list)
    for r in new:
        by_place[spot(r)].append(r)
    worst = [{"name": n, "reports": len(rs), "open": sum(r["status"] != "cleaned" for r in rs)} for n, rs in by_place.items()]

    hours = [(r["closed"] - r["created"]) / 3600 for r in cleaned]
    proofs = [proof(r) for r in cleaned]
    return {
        "year": year, "month": number, "current": start <= now < end,
        "reported": len(new), "by_camera": sum(r["source"] == "camera" for r in new),
        "cleaned": len(cleaned), "removed_kg": sum(r["load_kg"] for r in cleaned),
        "median_hours": round(statistics.median(hours), 1) if hours else None,
        "left": len(left),
        # The risk score is only known for today, so late places are not given for past months.
        "late": sum(r["status"] == "open" and r["score"] >= URGENT and now - r["created"] > LATE_HOURS * 3600 for r in left)
        if start <= now < end else None,
        "late_hours": LATE_HOURS,
        "proof": {k: proofs.count(k) for k in ("ai", "person", "simulated")},
        "simulated": len({r["id"] for r in new + cleaned + left if r["simulated"]}),
        "total": len({r["id"] for r in new + cleaned + left}),
        "days": days, "worst": sorted(worst, key=lambda w: (-w["reports"], -w["open"], w["name"]))[:5],
    }
