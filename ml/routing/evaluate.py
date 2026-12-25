"""Held-out dynamic-city comparison using the simulator's actual final objective."""
import argparse
import hashlib
import json
import math
import time
from pathlib import Path

import torch

from backend.app import config, routing

from .baselines import ASSUMPTIONS, nearest, ortools, planner
from .policy import load_policy
from .simulator import City, generate_city


METHODS = {"nearest": nearest, "planner": planner, "ortools": ortools}
MEASUREMENTS = ("cost", "km", "risk_hours", "makespan_hours", "runtime_ms")


def _positive(value):
    result = int(value)
    if result < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return result


def _held_out(metadata, start, stop):
    if start < 200000:
        raise ValueError("Evaluation seeds must start at 200000 or above")
    for key in ("train_seed_range", "validation_seed_range"):
        span = metadata.get(key)
        if (not isinstance(span, dict)
                or not isinstance(span.get("start"), int)
                or not isinstance(span.get("stop"), int)
                or span["start"] < 0 or span["stop"] < span["start"]):
            raise ValueError(f"Checkpoint must provide {key} as a valid half-open {{start, stop}} range")
        if max(start, span["start"]) < min(stop, span["stop"]):
            raise ValueError(f"Evaluation seeds overlap checkpoint {key}")


def _checks(city, scenario):
    """Independently audit served IDs, release times, capacities, and final cost."""
    expected = {job["id"]: job for job in scenario["jobs"]}
    ids = [visit["id"] for visit in city.visits]
    served = len(ids) == len(expected) and set(ids) == set(expected)
    position = [scenario["depot"] for _ in range(scenario["trucks"])]
    loads = [0.0] * scenario["trucks"]
    ready = [0.0] * scenario["trucks"]
    distance, risk = 0.0, 0.0
    feasible, released = True, True
    pickups = []
    for leg in city.trace:
        truck = leg["truck"]
        if truck not in range(scenario["trucks"]):
            feasible = False
            continue
        action = leg["action"]
        if action != -1 and action not in expected:
            feasible = False
            continue
        job = None if action == -1 else expected[action]
        target = scenario["depot"] if job is None else job
        km = routing.km(position[truck], target)
        distance += km
        feasible &= leg["depart"] >= ready[truck] - 1e-9
        feasible &= math.isclose(leg["arrival"], leg["depart"] + km / config.TRUCK_SPEED_KMH,
                                 abs_tol=1e-9)
        if job is None:
            loads[truck] = 0.0
        else:
            pickups.append(action)
            released &= leg["depart"] >= job["release"] - 1e-9
            loads[truck] += job["load"]
            risk += job["score"] * (leg["arrival"] - job["release"])
        feasible &= 0 <= loads[truck] <= config.TRUCK_CAPACITY_KG + 1e-9
        feasible &= math.isclose(leg["load"], loads[truck], abs_tol=1e-9)
        position[truck] = target
        ready[truck] = leg["arrival"] + (config.STOP_MINUTES / 60 if job is not None else 0)
    feasible &= pickups == ids
    returned = all(routing.km(point, scenario["depot"]) < 1e-9 and load == 0
                   for point, load in zip(position, loads))
    objective = (math.isclose(city.km, distance, rel_tol=1e-9, abs_tol=1e-9)
                 and math.isclose(city.risk_hours, risk, rel_tol=1e-9, abs_tol=1e-9)
                 and math.isclose(city.cost, distance + routing.WAIT_WEIGHT * risk,
                                  rel_tol=1e-9, abs_tol=1e-9))
    return {"all_jobs_served": served, "feasible": bool(feasible),
            "released_jobs_only": bool(released), "returned_to_depot": returned,
            "objective_verified": objective}


def _run(scenario, choose):
    city = City(scenario)
    start = time.perf_counter()
    decision_ms, decisions = 0.0, 0
    while not city.done:
        tick = time.perf_counter()
        action = choose(city)
        decision_ms += (time.perf_counter() - tick) * 1000
        if action not in city.actions:
            raise RuntimeError(f"Method chose unavailable action {action} at seed {scenario['seed']}")
        city.step(action)
        decisions += 1
        # At most one nonterminal unload per pickup, plus an initial partial-load return.
        if decisions > 2 * len(scenario["jobs"]) + scenario["trucks"]:
            raise RuntimeError("Method failed to complete within the finite dispatch bound")
    elapsed = (time.perf_counter() - start) * 1000
    checks = _checks(city, scenario)
    if not all(checks.values()):
        raise RuntimeError(f"Invalid rollout at seed {scenario['seed']}: {checks}")
    return {**city.metrics(), **checks, "runtime_ms": elapsed,
            "decision_runtime_ms": decision_ms, "decisions": decisions,
            "visits": city.visits, "trace": city.trace}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--cities", type=_positive, default=20)
    parser.add_argument("--jobs", type=_positive, default=12)
    parser.add_argument("--trucks", type=_positive, default=2)
    parser.add_argument("--seed", type=int, default=200000)
    parser.add_argument("--output", type=Path, default=Path("data/routing/results.json"))
    args = parser.parse_args(argv)
    if args.seed < 200000:
        parser.error("--seed must be >= 200000 (held-out evaluation range)")
    if args.checkpoint.resolve() == args.output.resolve():
        parser.error("--output must not overwrite --checkpoint")
    torch.set_num_threads(1)
    policy = load_policy(args.checkpoint)
    policy.eval()
    metadata = getattr(policy, "metadata", None)
    if not isinstance(metadata, dict):
        parser.error("Checkpoint is missing training/validation seed metadata")
    try:
        _held_out(metadata, args.seed, args.seed + args.cities)
    except ValueError as exc:
        parser.error(str(exc))
    methods = {**METHODS, "rl": policy.choose}
    rows = []
    with torch.inference_mode():
        for seed in range(args.seed, args.seed + args.cities):
            scenario = generate_city(seed, jobs=args.jobs, trucks=args.trucks)
            # The exact same immutable scenario is copied by every City constructor.
            rows.append({"seed": seed, "scenario": scenario,
                         "methods": {name: _run(scenario, choose) for name, choose in methods.items()}})
    summary = {}
    for name in methods:
        values = [row["methods"][name] for row in rows]
        summary[name] = {
            "mean": {key: sum(value[key] for value in values) / len(values) for key in MEASUREMENTS},
            "all_jobs_served": all(value["all_jobs_served"] for value in values),
            "feasible": all(value["feasible"] for value in values),
            "released_jobs_only": all(value["released_jobs_only"] for value in values),
            "returned_to_depot": all(value["returned_to_depot"] for value in values),
            "objective_verified": all(value["objective_verified"] for value in values),
        }
    checkpoint_hash = hashlib.sha256(args.checkpoint.read_bytes()).hexdigest()
    assumptions = {
        **ASSUMPTIONS,
        "evaluation_objective": "Actual final simulator km + WAIT_WEIGHT * risk_hours, not planning surrogate or rounded solver objective.",
        "simulator": "Nonpreemptive dispatch; release/readiness event advancement; automatic final depot returns, included in distance and makespan. Depot unload has zero service duration; pickup service uses STOP_MINUTES.",
        "policy": "Greedy choose(city), eval mode and torch.inference_mode(), one CPU thread; no future observations.",
        "timing": "runtime_ms measures full rollout including simulator, excluding construction/checks/checkpoint load; decision_runtime_ms measures method calls only. Sequential CPU wall clock, no runtime normalization or synthetic values.",
        "comparison": "Same generated cities/trucks/releases and common final objective; baselines use observed feasible pickups while RL may proactively unload. No superiority claim is inferred from the results.",
        "seed_ranges": "All seed ranges are half-open; evaluation starts at >=200000 and is disjoint from recorded training and validation ranges.",
        "road_factor": routing.ROAD_FACTOR,
        "wait_weight": routing.WAIT_WEIGHT,
        "truck_capacity_kg": config.TRUCK_CAPACITY_KG,
        "truck_speed_kmh": config.TRUCK_SPEED_KMH,
        "stop_minutes": config.STOP_MINUTES,
    }
    result = {
        "config": {"cities": args.cities, "jobs": args.jobs, "trucks": args.trucks,
                   "seed": args.seed, "seed_range": {"start": args.seed, "stop": args.seed + args.cities}},
        "checkpoint": {"path": str(args.checkpoint), "sha256": checkpoint_hash, "metadata": metadata},
        "assumptions": assumptions, "summary": summary, "cities": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "seed": args.seed, "cities": args.cities,
                      "summary": summary}, separators=(",", ":"), allow_nan=False))
    return result


if __name__ == "__main__":
    main()
