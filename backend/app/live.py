"""Live demo: one simulated city where reports arrive while the trucks drive, played by two methods."""
import sys
from functools import lru_cache

from . import config

# The simulator lives in ml/, next to the RL training code.
if str(config.ROOT) not in sys.path:
    sys.path.insert(0, str(config.ROOT))

POLICY = config.ROOT / "ml" / "weights" / "routing.pt"
URGENT = 70


@lru_cache(1)
def driver():
    """Our trained policy, or the planner when no trained policy is installed."""
    from ml.routing.baselines import planner

    if not POLICY.exists():
        return "Our route planner", planner
    from ml.routing.guided import load

    return "Houmti AI (reinforcement learning)", load(POLICY).choose


def play(scenario, choose):
    from ml.routing.simulator import City

    city = City(scenario)
    while not city.done:
        city.step(choose(city))
    urgent = {j["id"] for j in scenario["jobs"] if j["score"] >= URGENT}
    waits = [60 * (v["arrival"] - v["release"]) for v in city.visits if v["id"] in urgent]
    return {
        "trace": [{k: leg[k] for k in ("action", "truck", "depart", "arrival")} for leg in city.trace],
        "km": round(city.km, 1), "urgent_wait_min": round(sum(waits) / len(waits), 1) if waits else None,
        "hours": city.now, "cost": round(city.cost, 2),
    }


def on_land(scenario):
    """The simulator ignores the coast. For Rabat, move reports that fall in the sea to the other side of the depot."""
    d = scenario["depot"]
    if (d["lat"], d["lon"]) == (34.0150, -6.8330):
        for j in scenario["jobs"]:
            if j["lon"] < -6.836 and j["lat"] > 34.0190 + 0.78 * (j["lon"] + 6.8495):
                j["lat"], j["lon"] = 2 * d["lat"] - j["lat"], 2 * d["lon"] - j["lon"]
    return scenario


@lru_cache(64)
def simulation(seed, reports, trucks):
    from ml.routing.baselines import nearest
    from ml.routing.simulator import generate_city

    scenario = on_land(generate_city(seed, jobs=reports, trucks=trucks))
    name, choose = driver()
    return {
        "seed": seed, "depot": scenario["depot"], "trucks": trucks, "urgent_score": URGENT, "jobs": scenario["jobs"],
        "runs": [{"name": "Nearest stop first", **play(scenario, nearest)}, {"name": name, **play(scenario, choose)}],
    }
