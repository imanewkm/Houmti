"""Who is responsible for a place: the tram company, the bus company, or the city."""
import json

import numpy as np
from fastapi import HTTPException

from . import config
from .geo import M_PER_DEG

# Real names, used as examples only: none of them is a partner or has approved this demo.
COMPANIES = {
    "city": {"name": "City of Casablanca", "kind": "streets, parks and beaches"},
    "tram": {"name": "Casatramway", "kind": "tram stops and trams"},
    "bus": {"name": "Alsa", "kind": "bus stops and buses"},
}
STOP_RADIUS_M = 25  # our assumption: waste this close to a stop belongs to its company

# Vehicles move, so their position means nothing. They are placed at the depot until a real fleet is connected.
VEHICLES = [
    {"id": "tram-vehicle-12", "company": "tram", "name": "Tram 12 (example)", "vehicle": True},
    {"id": "bus-vehicle-7", "company": "bus", "name": "Bus 7 (example)", "vehicle": True},
]


def _load():
    stops = json.loads(config.PLACES.read_text(encoding="utf-8"))["places"] if config.PLACES.exists() else []
    stops = [{**p, "lat": p["points"][0][0], "lon": p["points"][0][1], "vehicle": False} for p in stops]
    return stops, [{**v, "lat": config.CITY_LAT, "lon": config.CITY_LON} for v in VEHICLES]


STOPS, _vehicles = _load()
PLACES = {p["id"]: p for p in STOPS + _vehicles}
_points = np.array([q for p in STOPS for q in p["points"]]).reshape(-1, 2)
_stop_of = [p for p in STOPS for _ in p["points"]]


def find(place_id):
    if place_id not in PLACES:
        raise HTTPException(404, "This stop or vehicle is not known.")
    return PLACES[place_id]


def search(company, text, limit=30):
    text = text.strip().lower()
    return [public(p) for p in PLACES.values() if p["company"] == company and text in p["name"].lower()][:limit]


def public(place):
    return {k: place[k] for k in ("id", "name", "company", "lat", "lon", "vehicle")} | {
        "company_name": COMPANIES[place["company"]]["name"]
    }


def _nearest(lat, lon):
    if not len(_points):
        return None, float("inf")
    d = np.hypot((_points[:, 1] - lon) * np.cos(np.radians(lat)), _points[:, 0] - lat) * M_PER_DEG
    k = int(d.argmin())
    return _stop_of[k], float(d[k])


def at(lat, lon):
    """The stop at this position, or None when it is the city's street."""
    stop, distance = _nearest(lat, lon)
    return stop if distance <= STOP_RADIUS_M else None


def nearest_name(lat, lon):
    """Names a street by its closest stop, when there is one in walking distance."""
    stop, distance = _nearest(lat, lon)
    return stop["name"] if distance <= 600 else None
