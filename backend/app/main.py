import io
import json
import logging
import re
import threading
import time
import uuid
from contextlib import asynccontextmanager
from typing import Literal

import segno
from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from . import accounts, cameras, config, db, limits, live, places, rewards, risk, summary, trucks, whatsapp
from .detector import Detector
from .geo import Nature, distance_m
from .people import People
from .verify import verify, verify_fixed

MAX_BYTES = 15_000_000
MERGE_METERS = 15
CITY_RADIUS_M = 40_000  # reports from another demo city stay in the database but are not shown
Company = Literal["city", "tram", "bus"]


@asynccontextmanager
async def lifespan(_):
    threading.Thread(target=warm_up, daemon=True).start()
    stop = threading.Event()
    threading.Thread(target=send_trucks, args=(stop,), daemon=True).start()
    yield
    stop.set()


def warm_up():
    """The first run of each model is slow, and WhatsApp waits only 15 seconds."""
    detector.warm_up()
    try:
        people.hide_photo(Image.new("RGB", (640, 640)))
    except Exception as err:
        print("People model warm-up failed:", err)


def send_trucks(stop):
    """Trucks are sent all the time, also when nobody has the app open."""
    while not stop.wait(2):
        try:
            move_trucks()
        except Exception:
            logging.getLogger("uvicorn.error").exception("Sending the trucks failed. Trying again.")


app = FastAPI(title="Houmti", lifespan=lifespan)
detector = Detector()
people = People()
nature = Nature()
config.PHOTOS.mkdir(parents=True, exist_ok=True)


def read_photo(raw):
    """Decode the photo. Encoding it again later removes EXIF data such as the phone's exact location."""
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "Photo is larger than 15 MB.")
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    except Exception:
        raise HTTPException(415, "This file is not a readable photo.")
    im.thumbnail((1280, 1280))
    return im


def keep_photo(im):
    name = uuid.uuid4().hex + ".jpg"
    im.save(config.PHOTOS / name, "JPEG", quality=88)
    return name


def look(raw, who):
    """A photo from a person: find the waste, hide the people, then keep it. Without the hiding, nothing is kept."""
    limits.allow(f"photo {who}", limits.PHOTOS)
    im = read_photo(raw)
    found = detector.detect(im)
    try:
        im = people.hide_photo(im)
    except Exception:
        logging.getLogger("uvicorn.error").exception("People could not be hidden, so the photo was not kept.")
        raise HTTPException(503, "Photos cannot be accepted right now. Try again later.")
    name = keep_photo(im)
    (config.PHOTOS / (name + ".json")).write_text(json.dumps(found))
    return name, found


def address(request: Request):
    return request.client.host if request.client else ""


def view(row):
    d = dict(row)
    del d["wallet"]  # private
    for k in ("detections", "after_detections", "verification"):
        d[k] = json.loads(d[k]) if d[k] else None
    d["hazard"], d["simulated"] = bool(d["hazard"]), bool(d["simulated"])
    hours = ((d["closed"] or time.time()) - d["created"]) / 3600
    d["score"], d["breakdown"] = risk.score(
        d["detections"], d["amount"], d["hazard"], nature.nearest(d["lat"], d["lon"]), hours
    )
    d["load_kg"] = risk.load_kg(d["amount"])
    d["company_name"] = places.COMPANIES[d["company"]]["name"]
    d["place_name"] = places.PLACES[d["place"]]["name"] if d["place"] in places.PLACES else None
    return d


def get(con, report_id):
    row = con.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Report not found.")
    return row


@app.get("/api/config")
def get_config():
    return {
        "city": config.CITY, "lat": config.CITY_LAT, "lon": config.CITY_LON,
        "model": detector.name, "trained": detector.trained, "nature": bool(nature.layers),
        "companies": [{"id": k, **v} for k, v in places.COMPANIES.items()],
    }


def phone_wallet(x_wallet: str = Header("", max_length=100)):
    """Sent as a header, so this secret never appears in addresses or logs."""
    if x_wallet and len(x_wallet) < 32:
        raise HTTPException(422, "Unreadable wallet.")
    return rewards.fingerprint(x_wallet)


def my_wallet(phone: str = Depends(phone_wallet), visitor: accounts.Visitor = Depends()):
    """The account's wallet when somebody is logged in, otherwise the one of this phone."""
    return visitor.account["wallet"] if visitor.account else phone


accounts.routes(app, phone_wallet)


@app.get("/api/places")
def place_search(company: Company, q: str = Query("", max_length=80)):
    return places.search(company, q)


@app.get("/api/qr.svg")
def qr(request: Request, path: str = Query(pattern=r"^/#/[a-z]+\?[a-zA-Z0-9=_-]{1,120}$")):
    """A QR code that opens one page of this app, and nothing else."""
    out = io.BytesIO()
    segno.make((config.PUBLIC_URL or str(request.base_url).rstrip("/")) + path, error="m").save(out, kind="svg", scale=8, border=2, xmldecl=False)
    return Response(out.getvalue(), media_type="image/svg+xml")


@app.get("/api/places/{place_id}")
def place(place_id: str):
    return places.public(places.find(place_id))


@app.post("/api/analyze")
def analyze(photo: UploadFile = File(...), who: str = Depends(address)):
    name, found = look(photo.file.read(MAX_BYTES + 1), who)
    return {"photo": name, "detections": found, "amount": risk.amount_of(found), "model": detector.name}


class NewReport(BaseModel):
    photo: str
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    place: str | None = Field(None, max_length=80)  # from the QR code of a stop or vehicle
    hazard: bool = False
    note: str = Field("", max_length=300)
    reporter: str = Field("", max_length=40)


@app.post("/api/reports")
def create(r: NewReport, wallet: str = Depends(my_wallet), who: str = Depends(address)):
    return file_report(**r.model_dump(), wallet=wallet, who=who)


def file_report(photo, lat=None, lon=None, place=None, hazard=False, note="", reporter="", wallet="", source="citizen", who=""):
    """One road for every report by a person, from the app or from WhatsApp."""
    limits.allow(f"report {wallet or who}", limits.REPORTS)
    side = config.PHOTOS / (photo + ".json")
    if not re.fullmatch(r"[0-9a-f]{32}\.jpg", photo) or not side.exists():
        raise HTTPException(400, "Analyze the photo first.")
    found = json.loads(side.read_text())
    amount = risk.amount_of(found)
    reporter = reporter.strip()
    if place:
        spot = places.find(place)
        lat, lon = spot["lat"], spot["lon"]
    elif lat is None or lon is None:
        raise HTTPException(400, "Mark the place first.")
    else:
        spot = places.at(lat, lon)
    with db.connect() as con:
        if con.execute("SELECT 1 FROM reports WHERE photo=?", (photo,)).fetchone():
            raise HTTPException(409, "This photo was already reported.")
        for row in con.execute("SELECT * FROM reports WHERE status='open'").fetchall():
            same = row["place"] == spot["id"] if spot else (
                row["place"] is None and distance_m(lat, lon, row["lat"], row["lon"]) <= MERGE_METERS
            )
            if (amount > 0 or hazard) and same:
                con.execute(
                    "UPDATE reports SET merged=merged+1, hazard=MAX(hazard,?) WHERE id=?", (int(hazard), row["id"])
                )
                # The photo showing the most waste represents the place.
                if amount > row["amount"]:
                    con.execute(
                        "UPDATE reports SET photo=?, detections=?, amount=? WHERE id=?",
                        (photo, json.dumps(found), amount, row["id"]),
                    )
                # No reward when a camera found it first, or for confirming one's own report.
                own = row["wallet"] == wallet if wallet else row["reporter"] == reporter
                promised = row["source"] != "camera" and not own and rewards.promise(
                    con, wallet, reporter, rewards.CONFIRM, "confirmed a report", row["id"], row["place"]
                )
                return {**view(get(con, row["id"])), "was_merged": True, "promised": rewards.CONFIRM if promised else 0}
        # A truck leaves only when the AI saw waste, or when a person has confirmed it. The "dangerous" box is a claim.
        status = "open" if amount > 0 else "review"
        rid = db.insert(
            con, lat=lat, lon=lon, status=status, hazard=int(hazard), note=note.strip(),
            reporter=reporter, photo=photo, detections=found, amount=amount,
            company=spot["company"] if spot else "city", place=spot["id"] if spot else None, wallet=wallet, source=source,
        )
        promised = rewards.promise(con, wallet, reporter, rewards.REPORT, "new report", rid, spot["id"] if spot else None)
        return {**view(get(con, rid)), "was_merged": False, "promised": rewards.REPORT if promised else 0}


whatsapp.routes(app, look, file_report)


@app.get("/api/reports")
def list_reports(company: Company | None = None, visitor: accounts.Visitor = Depends()):
    visitor.check(company)
    return reports(company)


@app.get("/api/mine")
def my_reports(wallet: str = Depends(my_wallet)):
    """What became of the places this phone reported or confirmed."""
    if not wallet:
        return []
    with db.connect() as con:
        rows = con.execute(
            """SELECT * FROM reports WHERE wallet=?1 OR id IN (SELECT report_id FROM points WHERE wallet=?1)
               ORDER BY created DESC LIMIT 50""", (wallet,),
        ).fetchall()
        won = {p["report_id"]: p for p in con.execute(
            "SELECT report_id, SUM(points) points, MAX(pending) pending FROM points WHERE wallet=? AND report_id IS NOT NULL GROUP BY report_id", (wallet,),
        )}
    keep = ("id", "created", "closed", "status", "photo", "after_photo", "place_name", "company_name", "lat", "lon", "merged")
    return [
        {**{k: r[k] for k in keep}, "points": won[r["id"]]["points"] if r["id"] in won else 0,
         "pending": bool(r["id"] in won and won[r["id"]]["pending"])}
        for r in map(view, rows)
    ]


def reports(company=None):
    with db.connect() as con:
        rows = con.execute("SELECT * FROM reports WHERE status!='rejected'").fetchall()
    rows = [
        r for r in rows
        if company in (None, r["company"])
        and distance_m(r["lat"], r["lon"], config.CITY_LAT, config.CITY_LON) <= CITY_RADIUS_M
    ]
    return sorted((view(r) for r in rows), key=lambda d: -d["score"])


def close(con, row):
    con.execute("UPDATE reports SET status='cleaned', closed=? WHERE id=?", (time.time(), row["id"]))
    rewards.confirm(con, row["id"])


@app.post("/api/reports/{report_id}/after")
def after(report_id: int, photo: UploadFile = File(...), visitor: accounts.Visitor = Depends(), who: str = Depends(address)):
    with db.connect() as con:
        row = get(con, report_id)
    visitor.check(row["company"])
    if row["status"] != "open":
        raise HTTPException(409, "This report is not open.")
    if not row["photo"]:
        raise HTTPException(409, "This report has no 'before' photo, so a cleanup cannot be checked.")
    name, found = look(photo.file.read(MAX_BYTES + 1), who)
    result = verify(config.PHOTOS / row["photo"], config.PHOTOS / name, json.loads(row["detections"]), found, bool(row["hazard"]))
    if not detector.trained and result["result"] == "verified":
        result.update(result="review", message="Same place. A person must confirm until our waste model is installed.")
    with db.connect() as con:
        row = get(con, report_id)
        if row["status"] != "open":
            raise HTTPException(409, "This report is not open.")
        con.execute(
            "UPDATE reports SET after_photo=?, after_detections=?, verification=? WHERE id=?",
            (name, json.dumps(found), json.dumps(result), report_id),
        )
        if result["result"] == "verified":
            close(con, row)
        elif result["result"] == "review":
            con.execute("UPDATE reports SET status='review' WHERE id=?", (report_id,))
        return view(get(con, report_id))


class Decision(BaseModel):
    decision: Literal["open", "cleaned", "rejected"]


@app.post("/api/reports/{report_id}/review")
def review(report_id: int, d: Decision, visitor: accounts.Visitor = Depends()):
    """An employee of the company settles what the AI could not."""
    with db.connect() as con:
        row = get(con, report_id)
        visitor.check(row["company"])
        if row["status"] != "review":
            raise HTTPException(409, "This report is not waiting for review.")
        if d.decision == "cleaned":
            close(con, row)
        else:
            con.execute("UPDATE reports SET status=? WHERE id=?", (d.decision, report_id))
            if d.decision == "rejected":
                rewards.cancel(con, report_id)
        return view(get(con, report_id))


def move_trucks(now=None):
    with db.connect() as con:
        companies = [r["company"] for r in con.execute("SELECT DISTINCT company FROM trucks")]
    for company in companies:
        rows = reports(company)
        with db.connect() as con:
            trucks.step(con, company, rows, now)


@app.get("/api/trucks")
def truck_list(company: Company, visitor: accounts.Visitor = Depends()):
    visitor.check(company)
    with db.connect() as con:
        return trucks.listing(con, company)


class Position(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class NewTruck(Position):
    company: Company
    name: str = Field(min_length=1, max_length=30)


@app.post("/api/trucks")
def add_truck(t: NewTruck, visitor: accounts.Visitor = Depends()):
    visitor.check(t.company)
    if not t.name.strip():
        raise HTTPException(422, "Give the truck a name.")
    with db.connect() as con:
        truck_id, key = trucks.add(con, t.company, t.name.strip(), t.lat, t.lon)
    return {"id": truck_id, "key": key}


class Mock(BaseModel):
    company: Company


@app.post("/api/trucks/mock")
def add_mock_trucks(m: Mock, visitor: accounts.Visitor = Depends()):
    """Two trucks with an invented GPS, to try the app without a real fleet."""
    visitor.check(m.company)
    with db.connect() as con:
        if con.execute("SELECT 1 FROM trucks WHERE company=? AND mock=1", (m.company,)).fetchone():
            raise HTTPException(409, "The mock trucks are already there.")
        for k, (lat, lon) in enumerate(trucks.MOCK_STARTS[m.company]):
            trucks.add(con, m.company, f"Truck {k + 1}", lat, lon, mock=True)
        return trucks.listing(con, m.company)


def truck_of(con, truck_id):
    row = con.execute("SELECT * FROM trucks WHERE id=?", (truck_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Truck not found.")
    return row


@app.post("/api/trucks/{truck_id}/gps")
def truck_gps(truck_id: int, p: Position, x_truck_key: str = Header("", max_length=100), visitor: accounts.Visitor = Depends()):
    """From the truck's GPS device with its key, or from the phone of a logged-in employee."""
    with db.connect() as con:
        row = truck_of(con, truck_id)
        if not trucks.has_key(row, x_truck_key):
            visitor.check(row["company"])
        if row["mock"]:
            raise HTTPException(409, "This is a mock truck. Add a real one to use its GPS.")
        con.execute("UPDATE trucks SET lat=?, lon=?, seen=? WHERE id=?", (p.lat, p.lon, time.time(), truck_id))
    return {"ok": True}


@app.post("/api/trucks/{truck_id}/remove")
def remove_truck(truck_id: int, visitor: accounts.Visitor = Depends()):
    with db.connect() as con:
        visitor.check(truck_of(con, truck_id)["company"])
        con.execute("DELETE FROM trucks WHERE id=?", (truck_id,))
    return {"ok": True}


@app.get("/api/simulation")
def simulation(seed: int = Query(500_000, ge=500_000, lt=600_000), reports: int = Query(20, ge=5, le=30), trucks: int = Query(2, ge=1, le=3)):
    """Seeds from 500000 are never used for training, validation or our published test."""
    return live.simulation(seed, reports, trucks)


@app.get("/api/stats")
def stats(company: Company | None = None, visitor: accounts.Visitor = Depends()):
    visitor.check(company)
    rows = reports(company)
    with db.connect() as con:
        top = con.execute(
            """SELECT reporter, SUM(points) points FROM points WHERE pending=0 AND points>0 AND reporter!=''
               GROUP BY wallet, reporter ORDER BY points DESC LIMIT 5"""
        ).fetchall()
    by = {s: [r for r in rows if r["status"] == s] for s in ("open", "review", "cleaned")}
    return {
        "open": len(by["open"]), "review": len(by["review"]), "cleaned": len(by["cleaned"]),
        "urgent": sum(r["score"] >= 60 for r in by["open"]),
        "removed_kg": sum(r["load_kg"] for r in by["cleaned"]),
        "leaders": [dict(t) for t in top],
    }


@app.get("/api/summary")
def month_summary(company: Company, year: int = Query(ge=2020, le=2100), month: int = Query(ge=1, le=12), visitor: accounts.Visitor = Depends()):
    visitor.check(company)
    return summary.month(reports(company), year, month)


class Move(BaseModel):
    company: Company


@app.post("/api/reports/{report_id}/move")
def move(report_id: int, m: Move, visitor: accounts.Visitor = Depends()):
    """The admin gives a report to another company when the automatic choice was wrong."""
    visitor.check()
    with db.connect() as con:
        if get(con, report_id)["status"] == "cleaned":
            raise HTTPException(409, "This place is already clean.")
        con.execute("UPDATE reports SET company=? WHERE id=?", (m.company, report_id))
        return view(get(con, report_id))


@app.get("/api/admin")
def admin(visitor: accounts.Visitor = Depends()):
    visitor.check()
    now = time.localtime()
    rows = reports()
    companies = []
    with db.connect() as con:
        cams = cameras.listing(con, None)
        for k, v in places.COMPANIES.items():
            mine = [r for r in rows if r["company"] == k]
            m = summary.month(mine, now.tm_year, now.tm_mon)
            given = rewards.given(con, k) if k in rewards.RIDES else None
            companies.append({
                "id": k, "name": v["name"], "waiting": sum(r["status"] == "open" for r in mine),
                "review": sum(r["status"] == "review" for r in mine), "late": m["late"], "reported": m["reported"],
                "cleaned": m["cleaned"], "median_hours": m["median_hours"], "tickets": given,
            })
        points = con.execute(
            "SELECT COALESCE(SUM(CASE WHEN pending=0 AND points>0 THEN points END),0) won, COALESCE(SUM(CASE WHEN pending=1 THEN points END),0) waiting, COUNT(DISTINCT NULLIF(wallet,'')) wallets FROM points"
        ).fetchone()
    return {
        "companies": companies, "simulated": sum(r["simulated"] for r in rows), "total": len(rows),
        "points": dict(points), "late_hours": summary.LATE_HOURS,
        "rules": {"report": rewards.REPORT, "confirm": rewards.CONFIRM, "daily": rewards.DAILY_REPORTS, "ticket": rewards.TICKET_POINTS, "monthly": rewards.MONTHLY_TICKETS},
        "system": {
            "model": detector.name, "trained": detector.trained, "nature": bool(nature.layers), "accounts": visitor.locked,
            "camera_key": bool(config.CAMERA_KEY), "public_url": config.PUBLIC_URL,
            "cameras": len(cams), "cameras_on": sum(c["seconds_ago"] <= max(180, 3 * (c["check_ms"] or 0) / 1000) for c in cams),
        },
    }


def need_wallet(wallet: str = Depends(my_wallet)):
    if not wallet:
        raise HTTPException(401, "This phone has no wallet yet.")
    return wallet


@app.get("/api/wallet")
def wallet_balance(wallet: str = Depends(need_wallet)):
    with db.connect() as con:
        return rewards.balance(con, wallet)


class Ride(BaseModel):
    company: Literal["tram", "bus"]


@app.post("/api/tickets")
def buy_ticket(r: Ride, wallet: str = Depends(need_wallet)):
    with db.connect() as con:
        rewards.buy(con, wallet, r.company)
        return rewards.balance(con, wallet)


class Code(BaseModel):
    code: str = Field(max_length=60)


@app.post("/api/tickets/look")
def look_ticket(c: Code):
    with db.connect() as con:
        return rewards.look(con, c.code)


@app.post("/api/tickets/use")
def use_ticket(c: Code, visitor: accounts.Visitor = Depends()):
    with db.connect() as con:
        visitor.check(rewards.look(con, c.code)["company"])
        return rewards.use(con, c.code)


@app.get("/api/cameras")
def camera_list(company: Company | None = None, visitor: accounts.Visitor = Depends()):
    visitor.check(company)
    with db.connect() as con:
        return cameras.listing(con, company)


@app.post("/api/cameras/{place_id}/status", dependencies=[Depends(cameras.known)])
def camera_status(place_id: str, s: cameras.Status):
    places.find(place_id)
    with db.connect() as con:
        cameras.seen(con, place_id, s.state, s.check_ms)
        _, row = cameras.following(con, place_id)
    return {"report": row["id"] if row else None, "status": row["status"] if row else None}


@app.post("/api/cameras/{place_id}/waste", dependencies=[Depends(cameras.known)])
def camera_waste(place_id: str, photo: UploadFile = File(...), found: list = Depends(cameras.detections)):
    """The camera has seen waste for long enough. One report per place, until the place is clean again."""
    spot = places.find(place_id)
    amount = risk.amount_of(found)
    if amount <= 0:
        raise HTTPException(422, "No waste in this photo.")
    name = keep_photo(read_photo(photo.file.read(MAX_BYTES + 1)))
    with db.connect() as con:
        _, row = cameras.following(con, place_id)
        if not row or row["status"] == "cleaned":
            row = con.execute("SELECT * FROM reports WHERE status='open' AND place=?", (place_id,)).fetchone()
            rid = row["id"] if row else db.insert(
                con, lat=spot["lat"], lon=spot["lon"], status="open", hazard=0, note="", reporter="", photo=name,
                detections=found, amount=amount, company=spot["company"], place=place_id, source="camera",
            )
            cameras.follow(con, place_id, rid, name, found)
            row = get(con, rid)
        return {"report": row["id"], "status": row["status"]}


@app.post("/api/cameras/{place_id}/clean", dependencies=[Depends(cameras.known)])
def camera_clean(place_id: str, photo: UploadFile = File(...), found: list = Depends(cameras.detections)):
    """The waste has been gone for long enough. The camera's own two photos are compared."""
    places.find(place_id)
    name = keep_photo(read_photo(photo.file.read(MAX_BYTES + 1)))
    with db.connect() as con:
        cam, row = cameras.following(con, place_id)
        if not row:
            return {"report": None, "status": None}
        if row["status"] == "open":
            before = json.loads(cam["before_detections"])
            result = verify_fixed(config.PHOTOS / cam["before_photo"], config.PHOTOS / name, before, found, bool(row["hazard"]))
            if result["result"] == "still_dirty":
                return {"report": row["id"], "status": "open"}
            con.execute(
                "UPDATE reports SET after_photo=?, after_detections=?, verification=? WHERE id=?",
                (name, json.dumps(found), json.dumps(result), row["id"]),
            )
            if result["result"] == "verified":
                close(con, row)
            else:
                con.execute("UPDATE reports SET status='review' WHERE id=?", (row["id"],))
        cameras.stop_following(con, place_id)
        return {"report": row["id"], "status": get(con, row["id"])["status"]}


app.mount("/photos", StaticFiles(directory=config.PHOTOS), name="photos")
DIST = config.ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="web")
