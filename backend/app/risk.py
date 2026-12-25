"""Nature-risk score. Deliberately a transparent formula: every part can be shown to the city."""

WEIGHTS = {"amount": 35, "type": 25, "nature": 25, "waiting": 15}
FULL_WAIT_HOURS = 72


def amount_of(detections):
    """0..1 from what the AI sees. Normal bins do not count as waste."""
    waste = [d for d in detections if d["label"] in ("garbage", "overflow")]
    area = sum(d["box"][2] * d["box"][3] for d in waste if d["label"] == "garbage")
    overflow = sum(d["label"] == "overflow" for d in waste)
    loose = len(waste) - overflow
    return round(min(1.0, 1.5 * area + 0.2 * overflow + 0.1 * loose), 3)


def type_factor(detections, hazard):
    labels = {d["label"] for d in detections}
    if hazard:
        return 1.0, "reported as dangerous waste"
    if "garbage" in labels:
        return 0.7, "loose waste, can spread"
    if "overflow" in labels:
        return 0.5, "overflowing bin"
    return 0.2, "no waste detected by AI"


def score(detections, amount, hazard, nearest, hours):
    tf, tf_why = type_factor(detections, hazard)
    if nearest is None:
        nf, nf_why = 0.0, "no nature data here"
    else:
        kind, d = nearest
        nf = max(0.0, min(1.0, (1000 - d) / 950))
        nf_why = f"{round(d)} m from {'water' if kind == 'water' else 'a green area'}"
    factors = {
        "amount": (amount, f"{round(amount * 100)}% of the amount scale"),
        "type": (tf, tf_why),
        "nature": (nf, nf_why),
        "waiting": (min(1.0, hours / FULL_WAIT_HOURS), f"waiting {round(hours)} h"),
    }
    parts = [
        {"name": k, "points": round(WEIGHTS[k] * f, 1), "max": WEIGHTS[k], "why": why}
        for k, (f, why) in factors.items()
    ]
    return round(sum(p["points"] for p in parts)), parts


def load_kg(amount):
    """Rough estimate, always shown as such."""
    return round(10 + 140 * amount)
