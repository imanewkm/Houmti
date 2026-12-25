"""Distances, and how close a point is to water or green areas."""
import json
import math

import numpy as np

from . import config

M_PER_DEG = 111_320.0


def distance_m(lat1, lon1, lat2, lon2):
    x = (lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(x, lat2 - lat1) * M_PER_DEG


MAX_NATURE_M = 5000


class Nature:
    """Nearest vertex of OpenStreetMap water and green shapes (vertices are densified to ~40 m)."""

    def __init__(self, path=config.NATURE):
        self.layers = {}
        if path.exists():
            for kind, pts in json.loads(path.read_text())["points"].items():
                if pts:
                    self.layers[kind] = np.array(pts)

    def nearest(self, lat, lon):
        best = None
        for kind, pts in self.layers.items():
            dx = (pts[:, 1] - lon) * math.cos(math.radians(lat))
            d = float(np.hypot(dx, pts[:, 0] - lat).min() * M_PER_DEG)
            if best is None or d < best[1]:
                best = (kind, d)
        # Far from every known shape means outside the downloaded area, not far from nature.
        return best if best and best[1] <= MAX_NATURE_M else None
