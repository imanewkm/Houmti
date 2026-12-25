"""Compare all routing methods on the same unseen cities. Every run is audited.

python -m ml.routing.compare --checkpoint ml/weights/routing.pt --cities 300
"""
import argparse
import math
import multiprocessing as mp
import statistics as st

import torch

from .baselines import nearest, planner
from .evaluate import _held_out, _run
from .guided import GuidedPolicy, load
from .simulator import generate_city

_rl = _rule = None


def _start(path):
    global _rl, _rule
    torch.set_num_threads(1)
    _rl, _rule = load(path), GuidedPolicy().eval()


def _city(task):
    seed, jobs, trucks = task
    scenario = generate_city(seed, jobs=jobs, trucks=trucks)
    score = {j["id"]: j["score"] for j in scenario["jobs"]}
    out = {}
    for name, choose in (("nearest stop", nearest), ("our planner", planner),
                         ("early unload", _rule.choose), ("RL", _rl.choose)):
        r = _run(scenario, choose)  # raises if a report is missed, a truck is overloaded or the cost is wrong
        wait = [(60 * (v["arrival"] - v["release"]), score[v["id"]]) for v in r["visits"]]
        out[name] = {"cost": r["cost"], "km": r["km"], "urgent": [w for w, s in wait if s >= 70],
                     "low": [w for w, s in wait if s < 40], "ms": r["decision_runtime_ms"] / r["decisions"]}
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--checkpoint", default="ml/weights/routing.pt")
    parser.add_argument("--cities", type=int, default=300)
    parser.add_argument("--seed", type=int, default=400_000)
    args = parser.parse_args(argv)
    _held_out(load(args.checkpoint).metadata, args.seed, args.seed + args.cities)
    with mp.Pool(min(6, mp.cpu_count()), initializer=_start, initargs=(args.checkpoint,)) as pool:
        for jobs, trucks in ((8, 2), (12, 2), (20, 2), (20, 3), (30, 3)):
            rows = pool.map(_city, [(args.seed + i, jobs, trucks) for i in range(args.cities)], chunksize=2)
            print(f"\n{jobs} reports, {trucks} trucks, {args.cities} cities")
            base = st.mean(r["our planner"]["cost"] for r in rows)
            for name in rows[0]:
                v = [r[name] for r in rows]
                gap = [r[name]["cost"] - r["our planner"]["cost"] for r in rows]
                margin = 1.96 * st.stdev(gap) / math.sqrt(len(gap))
                print(f"  {name:13} cost {st.mean(x['cost'] for x in v):7.2f} ({100 * st.mean(gap) / base:+5.1f}% +-{100 * margin / base:.1f})"
                      f"  km {st.mean(x['km'] for x in v):5.1f}  urgent wait {st.mean(w for x in v for w in x['urgent']):5.1f} min"
                      f"  low-risk wait {st.mean(w for x in v for w in x['low']):5.1f} min"
                      f"  cheaper in {sum(g < -1e-6 for g in gap)}, dearer in {sum(g > 1e-6 for g in gap)}  {st.mean(x['ms'] for x in v):.1f} ms", flush=True)


if __name__ == "__main__":
    main()
