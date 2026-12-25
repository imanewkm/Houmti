"""Measure the cleanup check on before/after halves cut from GBS collages.

Run: python ml/vision/eval_cleanup.py <folder with pair_*_before.jpg and pair_*_after.jpg>
The pairs were picked by a simple matcher, so a few may not be true pairs.
"""
import collections
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "backend"))
from PIL import Image  # noqa: E402
from app.detector import Detector  # noqa: E402
from app.risk import amount_of  # noqa: E402
from app.verify import compare_place, features  # noqa: E402


def main():
    det = Detector()
    before = sorted(pathlib.Path(sys.argv[1]).glob("pair_*_before.jpg"))
    after = [b.with_name(b.name.replace("before", "after")) for b in before]

    def load(p):
        found = det.detect(Image.open(p).convert("RGB"))
        return features(p, found), amount_of(found)

    B, A = [load(p) for p in before], [load(p) for p in after]

    def judge(b, a):
        place, _ = compare_place(b[0], a[0])
        if place == "different":
            return "refused"
        if a[1] > max(0.02, 0.2 * b[1]):
            return "still dirty"
        return "accepted" if place == "same" and b[1] > 0 else "human check"

    n, rnd = len(B), random.Random(42)
    print("cleaned, same place:", n, dict(collections.Counter(judge(b, a) for b, a in zip(B, A))), flush=True)
    wrong = [(i, j) for i in range(n) for j in rnd.sample([j for j in range(n) if j != i], 6)]
    print("other place:", len(wrong), dict(collections.Counter(judge(B[i], A[j]) for i, j in wrong)), flush=True)


if __name__ == "__main__":
    main()
