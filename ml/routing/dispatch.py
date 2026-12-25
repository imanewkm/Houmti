"""Measure what the app really does with a company's trucks (backend/app/trucks.py), on simulated days.

The closest free truck takes the most urgent report; when one truck is free, the trained policy
chooses its next stop. Same seeds as casablanca.py.

python -m ml.routing.dispatch --days 300
"""
import argparse
import statistics as st

from backend.app import live, trucks

from .baselines import nearest
from .simulator import City, generate_city


def play(seed, how):
    city = City(generate_city(seed, jobs=20, trucks=2))
    while not city.done:
        if how == "app":
            city.active, action = trucks.decide(city)
        else:
            action = (nearest if how == "nearest" else live.driver()[1])(city)
        city.step(action)
    urgent = {j["id"] for j in city.jobs if j["score"] >= live.URGENT}
    waits = [60 * (v["arrival"] - v["release"]) for v in city.visits if v["id"] in urgent]
    return city.cost, city.km, st.mean(waits) if waits else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=300)
    days = range(500_000, 500_000 + parser.parse_args().days)
    runs = {how: [play(s, how) for s in days] for how in ("nearest", "policy", "app")}
    for how, r in runs.items():
        wins = sum(a[0] < b[0] for a, b in zip(r, runs["nearest"]))
        print(f"{how:8} cost {st.mean(x[0] for x in r):6.1f}  km {st.mean(x[1] for x in r):5.1f}  "
              f"urgent wait {st.mean(x[2] for x in r if x[2] is not None):5.1f} min  better than nearest on {wins}/{len(r)} days")


if __name__ == "__main__":
    main()
