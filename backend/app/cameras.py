"""What the server knows about each camera: when it was last seen, and which report it is following."""
import hmac
import json
import time
from typing import Literal

from fastapi import Form, Header, HTTPException, Request
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from . import accounts, config, places


class Status(BaseModel):
    state: Literal["clean", "waste_seen", "reported", "clearing"]
    check_ms: int = Field(0, ge=0, le=600_000)


class Seen(BaseModel):
    """One detection made on the camera. Checked, because it comes from another device."""

    label: Literal["garbage", "overflow", "garbage_bin"]
    conf: float = Field(ge=0, le=1)
    box: tuple[float, float, float, float]


SEEN = TypeAdapter(list[Seen])


def known(request: Request, x_camera_key: str = Header("")):
    """Without a key, only a camera on this same computer is accepted."""
    if config.CAMERA_KEY:
        allowed = hmac.compare_digest(x_camera_key.encode(), config.CAMERA_KEY.encode())
    else:
        allowed = accounts.is_local(request)
    if not allowed:
        raise HTTPException(401, "Unknown camera.")


def detections(detections: str = Form(max_length=100_000)):
    try:
        found = SEEN.validate_json(detections)[:100]
    except ValidationError:
        raise HTTPException(422, "Unreadable detections.")
    return [
        {"label": d.label, "detail": d.label, "conf": d.conf, "box": [min(1.0, max(0.0, v)) for v in d.box]}
        for d in found
    ]


def seen(con, place_id, state, check_ms):
    con.execute(
        """INSERT INTO cameras (place, seen, state, check_ms) VALUES (?,?,?,?)
           ON CONFLICT(place) DO UPDATE SET seen=excluded.seen, state=excluded.state, check_ms=excluded.check_ms""",
        (place_id, time.time(), state, check_ms),
    )


def following(con, place_id):
    """The camera, and the report it follows, if any."""
    cam = con.execute("SELECT * FROM cameras WHERE place=?", (place_id,)).fetchone()
    if not cam or not cam["report_id"]:
        return cam, None
    return cam, con.execute("SELECT * FROM reports WHERE id=?", (cam["report_id"],)).fetchone()


def follow(con, place_id, report_id, photo, found):
    con.execute(
        """INSERT INTO cameras (place, seen, state, report_id, before_photo, before_detections) VALUES (?,?,?,?,?,?)
           ON CONFLICT(place) DO UPDATE SET report_id=excluded.report_id,
           before_photo=excluded.before_photo, before_detections=excluded.before_detections""",
        (place_id, time.time(), "reported", report_id, photo, json.dumps(found)),
    )


def stop_following(con, place_id):
    con.execute("UPDATE cameras SET report_id=NULL WHERE place=?", (place_id,))


def listing(con, company):
    rows = con.execute("SELECT place, seen, state, check_ms, report_id FROM cameras ORDER BY place").fetchall()
    out = []
    for r in rows:
        p = places.PLACES.get(r["place"])
        if p and company in (None, p["company"]):
            out.append({**places.public(p), **dict(r), "seconds_ago": max(0, round(time.time() - r["seen"]))})
    return out
