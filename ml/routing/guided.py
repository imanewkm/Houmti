"""RL policy that starts as our planner and learns when to choose a different next stop.

Training is policy improvement by rollout. At each decision of a simulated city, several next
stops are each played to the end of the day with the planner driving afterwards. The policy
then lowers its expected extra cost over those real outcomes. Because the network is added to
the planner's own score and starts at zero, the untrained policy drives like the planner, plus
one simple rule: empty the truck early when the planner's estimate says that is cheaper. Compare
against that rule too (compare.py does), to see what training itself adds.

The policy only ever sees released reports. Training seeds are below 100000, validation
100000-199999, and test seeds start at 200000.

python -m ml.routing.guided --cities 1200 --output ml/weights/routing.pt
"""
import argparse
import math
import multiprocessing as mp
import random
import statistics as st
import time
from copy import deepcopy

import numpy as np
import torch
from torch import nn

from backend.app import config, routing

from .baselines import planned_order, planner
from .simulator import FEATURE_DIM, City, generate_city

EXTRA = 10
CANDIDATES = 6
FORMAT = 3


def clone(city):
    """Cheap copy of a running city, so a choice can be tried without changing the original."""
    new = object.__new__(City)
    new.__dict__.update(city.__dict__)
    new.trucks = [dict(t) for t in city.trucks]
    new._reserved = set(city._reserved)
    new.visits, new.trace = list(city.visits), list(city.trace)
    return new


def options(city):
    """Candidate actions, their features, and the planner's estimated extra cost for each."""
    actions = city.actions
    jobs, order, cost = planned_order(city)
    if len(actions) == 1 or not jobs:
        return actions[:1], None, None
    best = cost(order)
    extra = {}
    for rank, index in enumerate(order):
        extra[jobs[index - 1]["id"]] = (cost([index] + [i for i in order if i != index]) - best, rank)
    if -1 in actions:
        extra[-1] = (cost(order, unload_first=True) - best, len(order))
    truck = city.trucks[city.active]
    places = {j["id"]: j for j in jobs}
    near = min(places, key=lambda i: (routing.km(truck, places[i]), i))
    # The planner's own choice always comes first, so ties keep the planner's decision.
    first = jobs[order[0] - 1]["id"]
    ranked = sorted((a for a in extra if a != first), key=lambda a: (extra[a][0], a))
    keep = [first] + ranked[:CANDIDATES - 1]
    for a in (near, -1):
        if a in extra and a not in keep:
            keep.append(a)
    base = dict(zip(actions, city.features()))
    others = [t for i, t in enumerate(city.trucks) if i != city.active]
    pending = city.pending
    rows = []
    for a in keep:
        place = city.depot if a == -1 else places[a]
        own = routing.km(truck, place)
        # When could another truck be there, counting the time until it is free?
        reach = min(((max(0.0, t["ready"] - city.now) + routing.km(t, place) / config.TRUCK_SPEED_KMH, routing.km(t, place))
                     for t in others), default=(2.0, 20.0))
        rows.append(np.concatenate([base[a], [
            extra[a][0] / 5, float(a == first), extra[a][1] / max(1, len(order)), float(a == near),
            reach[0], reach[1] / 10, (own - reach[1]) / 10, len(pending) / 20,
            sum(routing.km(place, p) < 1.5 for p in pending) / 10, len(others) / 3,
        ]]))
    return keep, np.asarray(rows, dtype=np.float32), np.asarray([extra[a][0] for a in keep], dtype=np.float32)


class GuidedPolicy(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = nn.Sequential(nn.Linear(FEATURE_DIM + EXTRA, 64), nn.ReLU(), nn.Linear(64, 64), nn.ReLU())
        self.head = nn.Sequential(nn.Linear(128, 64), nn.ReLU(), nn.Linear(64, 1))
        self.trust = nn.Parameter(torch.tensor(1.0))  # how much weight the planner's estimate gets
        nn.init.zeros_(self.head[-1].weight)
        nn.init.zeros_(self.head[-1].bias)
        self.metadata = {}

    def forward(self, x, extra, mask):
        """x: states x options x features. Returns one score per option."""
        h = self.encoder(x) * mask[..., None]
        mean = h.sum(1, keepdim=True) / mask.sum(1)[:, None, None]
        score = self.head(torch.cat([h, mean.expand_as(h)], -1)).squeeze(-1) - self.trust.abs() * extra
        return score.masked_fill(mask == 0, -1e9)

    @torch.inference_mode()
    def choose(self, city):
        keep, x, extra = options(city)
        if x is None:
            return keep[0]
        s = self(torch.from_numpy(x)[None], torch.from_numpy(extra)[None], torch.ones(1, len(keep)))
        return keep[int(s.argmax())]

    def save(self, path, metadata):
        torch.save({"format_version": FORMAT, "state_dict": self.state_dict(), "metadata": metadata}, path)


def load(path):
    data = torch.load(path, map_location="cpu", weights_only=True)
    if data.get("format_version") != FORMAT:
        raise ValueError("Not a guided routing policy")
    policy = GuidedPolicy()
    policy.load_state_dict(data["state_dict"])
    policy.metadata = data["metadata"]
    return policy.eval()


def finish(city, choose=planner):
    while not city.done:
        city.step(choose(city))
    return city.cost


def collect(task):
    """Play one city; at every decision, measure what each option really costs by the end."""
    seed, state = task
    torch.set_num_threads(1)
    rng = random.Random(seed + 7)
    city = City(generate_city(seed, jobs=rng.randint(8, 22), trucks=rng.choice((1, 2, 2, 3))))
    driver = None
    if state is not None:
        driver = GuidedPolicy()
        driver.load_state_dict(state)
    rows = []
    while not city.done:
        keep, x, extra = options(city)
        if x is None:
            city.step(keep[0])
            continue
        costs = []
        for a in keep:
            trial = clone(city)
            trial.step(a)
            costs.append(finish(trial))
        rows.append((x, extra, np.asarray(costs, dtype=np.float32)))
        # Sometimes leave the main path, so the policy also learns from unusual situations.
        if rng.random() < 0.15:
            city.step(rng.choice(keep))
        else:
            city.step(driver.choose(city) if driver else keep[0])
    return rows


def _play(task):
    seed, jobs, trucks, state = task
    torch.set_num_threads(1)
    choose = planner
    if state is not None:
        policy = GuidedPolicy()
        policy.load_state_dict(state)
        choose = policy.choose
    return finish(City(generate_city(seed, jobs=jobs, trucks=trucks)), choose)


def validate(pool, state, count):
    tasks = [(100_000 + i, (12, 16, 20)[i % 3], 2, state) for i in range(count)]
    return pool.map(_play, tasks, chunksize=4)


def tensors(rows):
    n = max(len(r[2]) for r in rows)
    x = torch.zeros(len(rows), n, FEATURE_DIM + EXTRA)
    extra, cost, mask = (torch.zeros(len(rows), n) for _ in range(3))
    for i, (f, e, c) in enumerate(rows):
        k = len(c)
        x[i, :k], extra[i, :k], mask[i, :k] = torch.from_numpy(f), torch.from_numpy(e), 1
        cost[i, :k] = torch.from_numpy(c - c[0])  # relative to the planner's choice
    return x, extra, cost, mask


def fit(policy, rows, epochs, lr):
    """Minimize the expected real cost of the policy's choices."""
    x, extra, cost, mask = tensors(rows)
    optimizer = torch.optim.AdamW(policy.parameters(), lr=lr, weight_decay=1e-3)
    steps = epochs * math.ceil(len(rows) / 256)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, steps)
    policy.train()
    for _ in range(epochs):
        total = 0.0
        for b in torch.randperm(len(rows)).split(256):
            p = policy(x[b], extra[b], mask[b]).softmax(-1)
            loss = (p * cost[b]).sum(-1).clamp(-20, 20).mean()
            optimizer.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(policy.parameters(), 1.0)
            optimizer.step()
            schedule.step()
            total += float(loss.detach()) * len(b)
    policy.eval()
    return total / len(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cities", type=int, default=1200, help="training cities per round")
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--validation-cities", type=int, default=240)
    parser.add_argument("--workers", type=int, default=max(1, mp.cpu_count() - 2))
    parser.add_argument("--output", default="ml/weights/routing.pt")
    args = parser.parse_args(argv)
    if args.cities * args.rounds > 100_000 or args.validation_cities > 100_000:
        parser.error("Training and validation seeds would overlap")
    torch.manual_seed(0)
    started = time.time()
    policy, rows, history = GuidedPolicy(), [], []
    with mp.Pool(args.workers) as pool:
        base = validate(pool, None, args.validation_cities)
        best, best_state = st.mean(base), deepcopy(policy.state_dict())
        print(f"planner validation cost {best:.3f}", flush=True)
        for n in range(args.rounds):
            state = policy.state_dict() if n else None
            tasks = [(args.cities * n + i, state) for i in range(args.cities)]
            for got in pool.imap_unordered(collect, tasks, chunksize=2):
                rows += got
            print(f"round {n + 1}: {len(rows)} decisions, {time.time() - started:.0f}s", flush=True)
            for lr in (1e-3, 3e-4):
                loss = fit(policy, rows, args.epochs, lr)
                cost = st.mean(validate(pool, policy.state_dict(), args.validation_cities))
                history.append({"round": n + 1, "lr": lr, "train_gain": loss, "validation_cost": cost})
                print(f"  lr {lr}: expected gain {loss:.3f}, validation {cost:.3f} ({100 * (cost / st.mean(base) - 1):+.2f}%)", flush=True)
                if cost < best:
                    best, best_state = cost, deepcopy(policy.state_dict())
    policy.load_state_dict(best_state)
    policy.save(args.output, {
        "method": "planner-guided policy improvement by rollout",
        "train_seed_range": {"start": 0, "stop": args.cities * args.rounds},
        "validation_seed_range": {"start": 100_000, "stop": 100_000 + args.validation_cities},
        "wait_weight": routing.WAIT_WEIGHT, "planner_validation_cost": st.mean(base),
        "best_validation_cost": best, "history": history, "training_seconds": time.time() - started,
    })
    print(f"saved {args.output}: {best:.3f} against planner {st.mean(base):.3f}")


if __name__ == "__main__":
    main()
