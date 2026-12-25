"""Is the 'after' photo the same place, and is the waste gone?

Bins of the same model carry the same stickers, so matching bins proves nothing. We compare the
surroundings: details on detected bins and waste are ignored, the rest must line up under one
realistic camera movement and be spread over the photo. If only the bins match, or the evidence is weak, a person decides.
"""
import cv2
import numpy as np

from .risk import amount_of

MIN_MATCHES = 18
MIN_SPREAD = 0.03  # part of the photo covered by the matching details
MAYBE_MATCHES = 10  # enough to ask a person instead of refusing
MARGIN = 0.02  # ignored border around each detected object


def features(path, detections=()):
    """Details of a photo, and which of them belong to the surroundings."""
    im = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_GRAYSCALE)
    s = 800 / max(im.shape)
    im = cv2.resize(im, None, fx=s, fy=s)
    h, w = im.shape
    keys, desc = cv2.SIFT_create(2000).detectAndCompute(im, None)
    pts = np.float32([k.pt for k in keys]).reshape(-1, 2)
    around = np.ones(len(pts), bool)
    for d in detections:
        x, y, bw, bh = d["box"]
        inside = (
            (pts[:, 0] >= (x - MARGIN) * w) & (pts[:, 0] <= (x + bw + MARGIN) * w)
            & (pts[:, 1] >= (y - MARGIN) * h) & (pts[:, 1] <= (y + bh + MARGIN) * h)
        )
        around &= ~inside
    return pts, desc, around, (w, h)


def _matches(a, b, only_around, min_spread=MIN_SPREAD):
    """Number of details that line up, or 0 when they are clustered or the movement is impossible."""
    (pa, da, ra, (wa, ha)), (pb, db, rb, (wb, hb)) = a, b
    if only_around:
        pa, da = pa[ra], da[ra] if da is not None else None
        pb, db = pb[rb], db[rb] if db is not None else None
    if da is None or db is None or len(da) < 8 or len(db) < 8:
        return 0
    best = {}
    for p in cv2.BFMatcher().knnMatch(da, db, k=2):
        if len(p) == 2 and p[0].distance < 0.75 * p[1].distance:
            m = p[0]
            if m.trainIdx not in best or m.distance < best[m.trainIdx].distance:
                best[m.trainIdx] = m
    if len(best) < 8:
        return 0
    src = np.float32([pa[m.queryIdx] for m in best.values()])
    dst = np.float32([pb[m.trainIdx] for m in best.values()])
    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 6.0)
    if H is None:
        return 0
    mask = mask.ravel() > 0
    if mask.sum() < 4:
        return 0

    def spread(p, w, h):
        return cv2.contourArea(cv2.convexHull(p[mask])) / (w * h)

    frame = np.float32([[0, 0], [wa, 0], [wa, ha], [0, ha]]).reshape(-1, 1, 2)
    moved = cv2.perspectiveTransform(frame, H).astype(np.float32)
    zoom = abs(cv2.contourArea(moved)) / (wa * ha)
    realistic = cv2.isContourConvex(moved) and np.linalg.det(H[:2, :2]) > 0 and 0.15 < zoom < 7
    if not realistic or min(spread(src, wa, ha), spread(dst, wb, hb)) < min_spread:
        return 0
    return int(mask.sum())


def compare_place(a, b):
    """'same', 'unsure' (weak, or only the bins match) or 'different', with the matching details."""
    n = _matches(a, b, True)
    if n >= MIN_MATCHES:
        return "same", n
    maybe = _matches(a, b, False, min_spread=0)
    return ("unsure" if maybe >= MAYBE_MATCHES else "different"), n


def verify(before, after, before_detections, after_detections, hazard=False):
    place, matches = compare_place(features(before, before_detections), features(after, after_detections))
    had, left = amount_of(before_detections), amount_of(after_detections)
    out = {"matching_details": matches, "before_amount": had, "after_amount": left}
    if place == "different":
        return {**out, "result": "different_place", "message": "This does not look like the same place. Retake it from the same angle, with the surroundings visible."}
    if left > max(0.02, 0.2 * had):
        return {**out, "result": "still_dirty", "message": "Waste is still visible."}
    if place == "unsure":
        return {**out, "result": "review", "message": "Some details match, but the surroundings could not be confirmed. A person must check."}
    if hazard or had <= 0:
        return {**out, "result": "review", "message": "Same place. A person must confirm this one, because the AI cannot judge this waste."}
    return {**out, "result": "verified", "message": "Same place, and the waste is gone."}


# A fixed camera always sees the same view, so it is compared point by point instead of by details.
# Measured on our 25 test photos: the same view with other light, noise and a slight shake scores 0.78
# or more, a covered lens 0.03 or less. Below this limit, a person decides.
SAME_VIEW = 0.70
UNCHANGED = 0.80


def _pattern(path):
    """Local contrast, which changes little between a sunny and a cloudy hour."""
    g = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_GRAYSCALE)
    g = cv2.GaussianBlur(cv2.resize(g, (320, 240), interpolation=cv2.INTER_AREA).astype(np.float32), (0, 0), 1.5)
    mean = cv2.GaussianBlur(g, (0, 0), 12)
    return (g - mean) / (np.sqrt(np.maximum(0, cv2.GaussianBlur((g - mean) ** 2, (0, 0), 12))) + 6)


def _area(detections):
    m = np.zeros((240, 320), bool)
    for d in detections:
        x, y, w, h = d["box"]
        rows = slice(int(max(0, y - MARGIN) * 240), int((y + h + MARGIN) * 240))
        m[rows, int(max(0, x - MARGIN) * 320):int((x + w + MARGIN) * 320)] = True
    return m


def _likeness(a, b, where):
    a, b = a[where], b[where]
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum() + 1e-6)) if len(a) else 0.0


def _overlap(a, b):
    """Shared part of two boxes, from 0 to 1."""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    both = max(0, w) * max(0, h)
    return both / (a[2] * a[3] + b[2] * b[3] - both + 1e-9)


def verify_fixed(before, after, before_detections, after_detections, hazard=False):
    """For a camera that does not move. A blocked or moved camera must never look like a cleanup."""
    a, b = _pattern(before), _pattern(after)
    around = ~_area(before_detections + after_detections)
    view = _likeness(a, b, around) if around.mean() >= 0.1 else 0.0  # too little left to compare
    waste = [d for d in before_detections if d["label"] in ("garbage", "overflow")]
    # An emptied bin stays where it was: seeing a normal bin there now is proof, so it may look the same.
    bins = [d["box"] for d in after_detections if d["label"] == "garbage_bin"]
    waste = [d for d in waste if d["label"] != "overflow" or not any(_overlap(d["box"], b) > 0.5 for b in bins)]
    had, left = amount_of(before_detections), amount_of(after_detections)
    out = {"view_likeness": round(view, 2), "before_amount": had, "after_amount": left}
    if left > max(0.02, 0.2 * had):
        return {**out, "result": "still_dirty", "message": "The camera still sees waste."}
    if view < SAME_VIEW:
        return {**out, "result": "review", "message": "The camera view changed or is blocked. A person must check."}
    if _likeness(a, b, _area(waste)) > UNCHANGED:
        return {**out, "result": "review", "message": "The place of the waste looks unchanged. A person must check."}
    if hazard or had <= 0:
        return {**out, "result": "review", "message": "A person must confirm this one, because the AI cannot judge this waste."}
    return {**out, "result": "verified", "message": "The camera sees the same place, and the waste is gone."}
