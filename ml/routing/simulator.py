"""Event-driven, nonpreemptive dispatch over released reports only. Times are hours."""
import math
import random

import numpy as np

from backend.app import config, routing

FEATURE_DIM = 14


def generate_city(seed, jobs=12, trucks=2):
    if jobs < 1 or trucks < 1:
        raise ValueError("jobs and trucks must be positive")
    rng = random.Random(seed)
    depot = {"lat": config.CITY_LAT, "lon": config.CITY_LON}
    stops = [
        {"id": i, "lat": depot["lat"] + rng.uniform(-0.025, 0.025),
         "lon": depot["lon"] + rng.uniform(-0.025, 0.025),
         "load": rng.randint(40, 180), "score": rng.randint(10, 100),
         "release": 0.0 if i < max(1, jobs // 3) else rng.uniform(0.05, 0.75)}
        for i in range(jobs)
    ]
    return {"seed": seed, "depot": depot, "trucks": trucks, "jobs": stops}


def _coordinate(point):
    return (math.isfinite(point["lat"]) and -90 <= point["lat"] <= 90
            and math.isfinite(point["lon"]) and -180 <= point["lon"] <= 180)


class City:
    def __init__(self, scenario):
        self.depot = dict(scenario["depot"])
        self.jobs = [dict(job) for job in scenario["jobs"]]
        count = scenario["trucks"]
        if not isinstance(count, int) or count < 1 or not _coordinate(self.depot):
            raise ValueError("Invalid depot or truck count")
        ids = [job["id"] for job in self.jobs]
        if len(set(ids)) != len(ids):
            raise ValueError("Job IDs must be unique")
        for job in self.jobs:
            if (not isinstance(job["id"], int) or job["id"] < 0 or not _coordinate(job)
                    or not math.isfinite(job["load"]) or not 0 < job["load"] <= config.TRUCK_CAPACITY_KG
                    or not math.isfinite(job["score"]) or not 0 <= job["score"] <= 100
                    or not math.isfinite(job["release"]) or job["release"] < 0):
                raise ValueError("Invalid job")
        self.trucks = [{**self.depot, "load": 0.0, "ready": 0.0} for _ in range(count)]
        self.now, self.active = 0.0, 0
        self.km, self.risk_hours = 0.0, 0.0
        self.visits, self.trace, self._reserved = [], [], set()
        self.done = False
        self._advance()

    @property
    def pending(self):
        return [job for job in self.jobs if job["id"] not in self._reserved and job["release"] <= self.now]

    @property
    def actions(self):
        if self.done:
            return []
        truck = self.trucks[self.active]
        choices = [job["id"] for job in self.pending
                   if truck["load"] + job["load"] <= config.TRUCK_CAPACITY_KG]
        if truck["load"] > 0:
            choices.append(-1)
        return choices

    @property
    def cost(self):
        return self.km + routing.WAIT_WEIGHT * self.risk_hours

    def _advance(self):
        if len(self._reserved) == len(self.jobs):
            for index, truck in enumerate(self.trucks):
                distance = routing.km(truck, self.depot)
                depart = max(self.now, truck["ready"])
                arrival = depart + distance / config.TRUCK_SPEED_KMH
                if distance > 0 or truck["load"]:
                    self.trace.append({"action": -1, "truck": index, "depart": depart,
                                       "arrival": arrival, "load": 0.0})
                self.km += distance
                truck.update(self.depot, load=0.0, ready=arrival)
            self.now = max(truck["ready"] for truck in self.trucks)
            self.done = True
            return
        while True:
            if self.pending:
                available = [i for i, truck in enumerate(self.trucks) if truck["ready"] <= self.now]
                if available:
                    self.active = min(available, key=lambda i: (self.trucks[i]["ready"], i))
                    return
            events = [truck["ready"] for truck in self.trucks if truck["ready"] > self.now]
            events += [job["release"] for job in self.jobs
                       if job["id"] not in self._reserved and job["release"] > self.now]
            self.now = min(events)

    def step(self, action):
        if action not in self.actions:
            raise ValueError("Action is unavailable or exceeds truck capacity")
        before = self.cost
        truck = self.trucks[self.active]
        target = self.depot if action == -1 else next(job for job in self.pending if job["id"] == action)
        distance = routing.km(truck, target)
        arrival = self.now + distance / config.TRUCK_SPEED_KMH
        self.km += distance
        if action == -1:
            truck.update(self.depot, load=0.0, ready=arrival)
        else:
            self.risk_hours += target["score"] * (arrival - target["release"])
            truck.update(lat=target["lat"], lon=target["lon"], load=truck["load"] + target["load"],
                         ready=arrival + config.STOP_MINUTES / 60)
            self._reserved.add(action)
            self.visits.append({"id": action, "truck": self.active, "arrival": arrival,
                                "release": target["release"], "load": truck["load"]})
        self.trace.append({"action": action, "truck": self.active, "depart": self.now,
                           "arrival": arrival, "load": truck["load"]})
        self._advance()
        return before - self.cost

    def features(self):
        truck = self.trucks[self.active]
        pending = {job["id"]: job for job in self.pending}
        rows = []
        for action in self.actions:
            job = self.depot if action == -1 else pending[action]
            distance = routing.km(truck, job)
            eta = distance / config.TRUCK_SPEED_KMH
            if action == -1:
                # Immediate objective delta of unloading now, and the risk-hours
                # delay this imposes on every currently released pickup.
                immediate = distance
                remaining_after = 1.0
                delay_risk = routing.WAIT_WEIGHT * eta * sum(
                    item["score"] for item in pending.values())
            else:
                age = self.now - job["release"]
                immediate = distance + routing.WAIT_WEIGHT * job["score"] * (age + eta)
                remaining_after = (config.TRUCK_CAPACITY_KG - truck["load"] - job["load"]) / config.TRUCK_CAPACITY_KG
                # Extra travel time if the truck unloads first and returns for this job.
                detour = (routing.km(truck, self.depot) + routing.km(self.depot, job) - distance) / config.TRUCK_SPEED_KMH
                delay_risk = routing.WAIT_WEIGHT * job["score"] * max(detour, 0.0)
            rows.append([
                distance / 10,
                0 if action == -1 else job["score"] / 100,
                0 if action == -1 else job["load"] / config.TRUCK_CAPACITY_KG,
                0 if action == -1 else (self.now - job["release"]) / 2,
                (config.TRUCK_CAPACITY_KG - truck["load"]) / config.TRUCK_CAPACITY_KG,
                routing.km(job, self.depot) / 10,
                (job["lon"] - truck["lon"]) * 111.32 * math.cos(math.radians(truck["lat"])) / 10,
                (job["lat"] - truck["lat"]) * 111.32 / 10,
                self.now / 2, float(action == -1),
                eta / 2, immediate / 10, remaining_after, delay_risk / 10,
            ])
        return np.asarray(rows, dtype=np.float32).reshape(-1, FEATURE_DIM)

    def metrics(self):
        return {"cost": self.cost, "km": self.km, "risk_hours": self.risk_hours,
                "served": len(self.visits), "jobs": len(self.jobs), "makespan_hours": self.now}
