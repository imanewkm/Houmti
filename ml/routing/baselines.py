"""Released-job rolling baselines; none reads City.jobs or future arrivals.

Each method dispatches only the active truck over its currently feasible jobs.
Other trucks are excluded: their positions are projected destinations, not idle
vehicles. Replan after every action; unload only when no pickup currently fits.
Planner and OR-Tools minimize the same finite-horizon surrogate: route distance
(including real-depot returns on overflow and at the end) plus WAIT_WEIGHT times
score-weighted arrival-minus-release hours for the observed jobs. Unseen arrivals
and the other trucks' future work are deliberately absent from that surrogate.
"""
import math

from backend.app import config, routing

from .simulator import City


ORTOOLS_SECONDS = 0.05
# Conservative milligram loads, micrometre-equivalent km, and microhour times.
LOAD_SCALE = 1_000_000
SCALE = 1_000_000

ASSUMPTIONS = {
    "information": "Released, unreserved jobs only; no future arrivals or oracle routes.",
    "dispatch": "All baselines replan for the active truck over the same currently feasible pickups; unload only if none fits.",
    "other_trucks": "Excluded from surrogate planning because their coordinates may be occupied trucks' projected destinations.",
    "surrogate": "Distance plus WAIT_WEIGHT * sum(score * (arrival - release)), with current location/load, service time, forced real-depot unloads on overflow, and final depot return.",
    "planner": "Backend-style nearest and urgent-insertion starts, followed by single-stop relocation and segment reversal; retain the lower surrogate cost.",
    "ortools": "Genuine OR-Tools CP-SAT Hamiltonian circuit with arrival/load propagation and forced depot detours on overflow; nearest-route complete hint; FEASIBLE or OPTIMAL required, otherwise fail explicitly.",
    "ortools_precision": "Capacity/load in conservative 1e-6 kg units; distances rounded to 1e-6 km; travel/service times rounded to 1e-6 hours; scores unrounded. Release/age terms are route-independent constants omitted from solver minimization.",
    "ortools_seconds_per_decision": ORTOOLS_SECONDS,
    "ortools_workers": 1,
}


def _candidates(city):
    actions = set(city.actions)
    jobs = [job for job in city.pending if job["id"] in actions]
    if not jobs and -1 not in actions:
        raise ValueError("No action is available; do not dispatch a finished city")
    return jobs


def nearest(city: City) -> int:
    """Backend nearest-first semantics, replanned from the active location."""
    jobs = _candidates(city)
    if not jobs:
        return -1
    truck = city.trucks[city.active]
    return min(jobs, key=lambda job: (routing.km(truck, job), job["id"]))["id"]


def _distances(city, jobs):
    # Index 0 is the active location, 1..n jobs, n+1 the actual depot.
    points = [city.trucks[city.active], *jobs, city.depot]
    return [[routing.km(a, b) for b in points] for a in points]


def planner(city: City) -> int:
    """Backend insertion/local-search semantics with actual start/load/depot."""
    jobs, order, _ = planned_order(city)
    return jobs[order[0] - 1]["id"] if jobs else -1


def planned_order(city: City):
    """The planner's jobs, visiting order (1-based indexes) and surrogate cost function."""
    jobs = _candidates(city)
    if not jobs:
        return [], [], None
    distances = _distances(city, jobs)
    depot = len(jobs) + 1
    initial_load = city.trucks[city.active]["load"]

    def cost(order, unload_first=False):
        position, load, elapsed, distance, risk = 0, initial_load, 0.0, 0.0, 0.0
        if unload_first:
            distance = distances[0][depot]
            position, load, elapsed = depot, 0.0, distance / config.TRUCK_SPEED_KMH
        for index in order:
            job = jobs[index - 1]
            if load + job["load"] > config.TRUCK_CAPACITY_KG:
                leg = distances[position][depot]
                distance += leg
                elapsed += leg / config.TRUCK_SPEED_KMH
                position, load = depot, 0.0
            leg = distances[position][index]
            distance += leg
            elapsed += leg / config.TRUCK_SPEED_KMH
            risk += job["score"] * (city.now + elapsed - job["release"])
            elapsed += config.STOP_MINUTES / 60
            position, load = index, load + job["load"]
        return distance + distances[position][depot] + routing.WAIT_WEIGHT * risk

    left, nearest_order, position = list(range(1, len(jobs) + 1)), [], 0
    while left:
        index = min(left, key=lambda j: (distances[position][j], jobs[j - 1]["id"]))
        left.remove(index)
        nearest_order.append(index)
        position = index
    urgent_order = []
    for index in sorted(nearest_order, key=lambda j: -jobs[j - 1]["score"]):
        urgent_order = min(
            (urgent_order[:i] + [index] + urgent_order[i:] for i in range(len(urgent_order) + 1)),
            key=cost,
        )

    def improve(order):
        best = cost(order)
        for _ in range(30):
            changed = False
            for index in list(order):
                without = [j for j in order if j != index]
                candidate = min(
                    (without[:i] + [index] + without[i:] for i in range(len(order))), key=cost
                )
                value = cost(candidate)
                if value < best - 1e-9:
                    order, best, changed = candidate, value, True
            for i in range(len(order) - 1):
                for j in range(i + 2, len(order) + 1):
                    candidate = order[:i] + order[i:j][::-1] + order[j:]
                    value = cost(candidate)
                    if value < best - 1e-9:
                        order, best, changed = candidate, value, True
            if not changed:
                break
        return order

    order = nearest_order if len(jobs) == 1 else min((improve(nearest_order), improve(urgent_order)), key=cost)
    return jobs, order, cost


def ortools(city: City) -> int:
    """Solve the observed active-truck route; never silently substitute a heuristic."""
    jobs = _candidates(city)
    if not jobs:
        return -1
    if len(jobs) == 1:
        return jobs[0]["id"]
    try:
        from ortools.sat.python import cp_model
    except ImportError as exc:
        raise RuntimeError("OR-Tools is required; run evaluation using the project's .venv Python") from exc

    distance = _distances(city, jobs)
    n, depot = len(jobs), len(jobs) + 1
    km = [[round(value * SCALE) for value in row] for row in distance]
    travel = [[round(value / config.TRUCK_SPEED_KMH * SCALE) for value in row] for row in distance]
    service = round(config.STOP_MINUTES / 60 * SCALE)
    capacity = math.floor(config.TRUCK_CAPACITY_KG * LOAD_SCALE)
    demand = [0] + [math.ceil(job["load"] * LOAD_SCALE) for job in jobs]
    first_load = {j: min(capacity, math.ceil(
        (city.trucks[city.active]["load"] + job["load"]) * LOAD_SCALE))
        for j, job in enumerate(jobs, 1)}
    horizon = n * (2 * max(max(row) for row in travel) + service) + 1
    model = cp_model.CpModel()
    arcs = {(i, j): model.NewBoolVar(f"arc_{i}_{j}")
            for i in range(n + 1) for j in range(n + 1) if i != j}
    model.AddCircuit([(i, j, arc) for (i, j), arc in arcs.items()])
    arrival = {j: model.NewIntVar(0, horizon, f"arrival_{j}") for j in range(1, n + 1)}
    loads = {j: model.NewIntVar(0, capacity, f"load_{j}") for j in range(1, n + 1)}
    detours = {}
    terms = []
    for (i, j), arc in arcs.items():
        if j == 0:
            terms.append(km[i][depot] * arc)
        elif i == 0:
            model.Add(arrival[j] == travel[0][j]).OnlyEnforceIf(arc)
            model.Add(loads[j] == first_load[j]).OnlyEnforceIf(arc)
            terms.append(km[0][j] * arc)
        else:
            unload = model.NewBoolVar(f"unload_{i}_{j}")
            detours[i, j] = unload
            model.Add(unload <= arc)
            model.Add(loads[i] + demand[j] >= capacity + 1).OnlyEnforceIf(unload)
            model.Add(loads[j] == demand[j]).OnlyEnforceIf(unload)
            model.Add(arrival[j] == arrival[i] + service + travel[i][depot] + travel[depot][j]).OnlyEnforceIf(unload)
            model.Add(loads[j] == loads[i] + demand[j]).OnlyEnforceIf([arc, unload.Not()])
            model.Add(arrival[j] == arrival[i] + service + travel[i][j]).OnlyEnforceIf([arc, unload.Not()])
            terms.extend((km[i][j] * arc, (km[i][depot] + km[depot][j] - km[i][j]) * unload))
    terms.extend(routing.WAIT_WEIGHT * job["score"] * arrival[j]
                 for j, job in enumerate(jobs, 1))
    model.Minimize(sum(terms))

    # A complete feasible assignment avoids spending the small budget finding a first route.
    left, order, position = list(range(1, n + 1)), [], 0
    while left:
        j = min(left, key=lambda k: (distance[position][k], jobs[k - 1]["id"]))
        left.remove(j)
        order.append(j)
        position = j
    route_arcs = set(zip([0, *order], [*order, 0]))
    hinted_detours = set()
    position, load, elapsed = 0, 0, 0
    for j in order:
        if position == 0:
            elapsed += travel[0][j]
            load = first_load[j]
        elif load + demand[j] > capacity:
            hinted_detours.add((position, j))
            elapsed += travel[position][depot] + travel[depot][j]
            load = demand[j]
        else:
            elapsed += travel[position][j]
            load += demand[j]
        model.AddHint(arrival[j], elapsed)
        model.AddHint(loads[j], load)
        elapsed += service
        position = j
    for edge, arc in arcs.items():
        model.AddHint(arc, int(edge in route_arcs))
    for edge, unload in detours.items():
        model.AddHint(unload, int(edge in hinted_detours))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = ORTOOLS_SECONDS
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    solver.parameters.cp_model_presolve = False
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"OR-Tools failed to produce a route: {solver.StatusName(status)} (budget {ORTOOLS_SECONDS}s)")
    first = next(j for j in range(1, n + 1) if solver.Value(arcs[0, j]))
    return jobs[first - 1]["id"]
