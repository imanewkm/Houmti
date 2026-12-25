"""Truck routes. Cost = distance driven + risk left waiting. The RL policy will use the same cost."""
from . import config
from .geo import distance_m

ROAD_FACTOR = 1.3  # streets are longer than straight lines
WAIT_WEIGHT = 0.1  # km-equivalent per risk point per hour of waiting; why 0.1: see ml/routing/RESULTS.md


def km(a, b):
    return distance_m(a["lat"], a["lon"], b["lat"], b["lon"]) * ROAD_FACTOR / 1000


def simulate(depot, order):
    """Drive one truck through `order`, returning to empty when full. Yields legs and total cost."""
    here, t, dist, wait, load, legs = depot, 0.0, 0.0, 0.0, 0.0, []

    def drive(to):
        nonlocal here, t, dist
        d = km(here, to)
        dist += d
        t += d / config.TRUCK_SPEED_KMH
        here = to

    for s in order:
        if load and load + s["load"] > config.TRUCK_CAPACITY_KG:
            drive(depot)
            legs.append({"depot": True, "lat": depot["lat"], "lon": depot["lon"], "eta_min": round(t * 60)})
            load = 0.0
        drive(s)
        load += s["load"]
        wait += s["score"] * t
        legs.append({"id": s["id"], "lat": s["lat"], "lon": s["lon"], "eta_min": round(t * 60)})
        t += config.STOP_MINUTES / 60
    if order:
        drive(depot)
    return {"legs": legs, "km": round(dist, 2), "cost": dist + WAIT_WEIGHT * wait, "wait": wait}


def total(depot, routes):
    return sum(simulate(depot, r)["cost"] for r in routes)


def nearest_first(depot, stops, trucks):
    routes, left, pos = [[] for _ in range(trucks)], list(stops), [depot] * trucks
    k = 0
    while left:
        s = min(left, key=lambda x: km(pos[k], x))
        left.remove(s)
        routes[k].append(s)
        pos[k] = s
        k = (k + 1) % trucks
    return routes


def optimize(depot, stops, trucks):
    """Improve two different starting plans and keep the better one."""
    starts = [insert_urgent_first(depot, stops, trucks), nearest_first(depot, stops, trucks)]
    return min((improve(depot, r) for r in starts), key=lambda r: total(depot, r))


def cheapest_insert(depot, routes, cost, s):
    best = None
    for k, r in enumerate(routes):
        for i in range(len(r) + 1):
            c = simulate(depot, r[:i] + [s] + r[i:])["cost"] - cost[k]
            if best is None or c < best[0]:
                best = (c, k, i)
    return best


def insert_urgent_first(depot, stops, trucks):
    routes, cost = [[] for _ in range(trucks)], [0.0] * trucks
    for s in sorted(stops, key=lambda x: -x["score"]):
        c, k, i = cheapest_insert(depot, routes, cost, s)
        routes[k].insert(i, s)
        cost[k] += c
    return routes


def improve(depot, routes):
    """Move single stops and reverse sections until nothing gets cheaper."""
    routes = [list(r) for r in routes]
    cost = [simulate(depot, r)["cost"] for r in routes]
    for _ in range(30):
        improved = False
        for s in [s for r in routes for s in r]:
            k = next(k for k, r in enumerate(routes) if s in r)
            i, before = routes[k].index(s), cost[k]
            routes[k].pop(i)
            cost[k] = simulate(depot, routes[k])["cost"]
            c, k2, i2 = cheapest_insert(depot, routes, cost, s)
            if c < before - cost[k] - 1e-9:
                routes[k2].insert(i2, s)
                cost[k2] += c
                improved = True
            else:
                routes[k].insert(i, s)
                cost[k] = before
        for k in range(len(routes)):
            for i in range(len(routes[k]) - 1):
                for j in range(i + 2, len(routes[k]) + 1):
                    r = routes[k]
                    cand = r[:i] + r[i:j][::-1] + r[j:]
                    c = simulate(depot, cand)["cost"]
                    if c < cost[k] - 1e-9:
                        routes[k], cost[k], improved = cand, c, True
        if not improved:
            break
    return routes


def plan(depot, stops, trucks=config.TRUCKS):
    base = nearest_first(depot, stops, trucks)
    best = optimize(depot, stops, trucks)

    def summary(routes):
        sims = [simulate(depot, r) for r in routes]
        return {"km": round(sum(s["km"] for s in sims), 1), "risk_hours": round(sum(s["wait"] for s in sims))}

    return {
        "depot": depot,
        "trucks": [{"truck": i + 1, **{k: v for k, v in simulate(depot, r).items() if k in ("legs", "km")}} for i, r in enumerate(best)],
        "ours": summary(best),
        "nearest_first": summary(base),
    }
