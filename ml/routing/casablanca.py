"""The numbers shown on the home page and in the pitch: our AI against always driving to the nearest stop, 300 simulated days.

python -m ml.routing.casablanca
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app import live  # noqa: E402

DAYS, REPORTS, TRUCKS, FIRST = 300, 20, 2, 500000  # days that were never used for training or for choosing the model


def mean(v):
    v = [x for x in v if x is not None]
    return sum(v) / len(v)


if __name__ == "__main__":
    runs = [live.simulation(FIRST + d, REPORTS, TRUCKS) for d in range(DAYS)]
    print("depot", runs[0]["depot"], "| the AI:", runs[0]["runs"][1]["name"])
    pairs = [r["runs"] for r in runs]
    for k in ("km", "urgent_wait_min", "cost"):
        print(f"{k}: nearest {mean([p[0][k] for p in pairs]):.1f}, ours {mean([p[1][k] for p in pairs]):.1f}")
    print(f"days with a lower cost: {sum(p[1]['cost'] < p[0]['cost'] for p in pairs)} of {DAYS}")
