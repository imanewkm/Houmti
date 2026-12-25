import io
import itertools
import json
import random
import time

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import accounts, config, db, limits, main, places, risk, routing, trucks
from app.verify import verify

client = TestClient(main.app)
WASTE = [{"label": "garbage", "detail": "garbage", "conf": 0.9, "box": [0.4, 0.6, 0.3, 0.3]}]


class Fake:
    """Stands for the YOLO model, so these tests check our logic and not the model."""

    name, trained, found = "fake", True, WASTE

    def detect(self, im):
        return self.found


class NoPeople:
    def hide_photo(self, im):
        return im


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    limits._seen.clear()
    monkeypatch.setattr(main, "people", NoPeople())
    with db.connect() as con:
        con.execute("DELETE FROM reports")
        con.execute("DELETE FROM points")
        con.execute("DELETE FROM cameras")
        con.execute("DELETE FROM tickets")
        con.execute("DELETE FROM accounts")
        con.execute("DELETE FROM sessions")
        con.execute("DELETE FROM trucks")
    accounts._wrong.clear()
    fake = Fake()
    monkeypatch.setattr(main, "detector", fake)
    return fake


def scene(seed, waste=False, shift=0):
    rnd = np.random.default_rng(seed)
    im = np.full((600, 800, 3), 200, np.uint8)
    for _ in range(140):
        x, y = int(rnd.integers(0, 780)), int(rnd.integers(0, 580))
        w, h = (int(v) for v in rnd.integers(10, 90, 2))
        cv2.rectangle(im, (x, y), (x + w, y + h), tuple(int(c) for c in rnd.integers(0, 255, 3)), -1)
    if waste:
        cv2.rectangle(im, (320, 360), (560, 540), (20, 20, 20), -1)
    m = np.float32([[1, 0.03, shift], [-0.03, 1, shift]])
    im = cv2.warpAffine(im, m, (800, 600)) if shift else im
    return ("p.jpg", cv2.imencode(".jpg", im)[1].tobytes(), "image/jpeg")


def report(photo, lat=33.56, lon=-7.62, **kw):
    a = client.post("/api/analyze", files={"photo": photo}).json()
    return client.post("/api/reports", json={"photo": a["photo"], "lat": lat, "lon": lon, "reporter": "Sam", **kw})


def test_score_bounds_and_hazard_first():
    worst, parts = risk.score(WASTE, 1.0, True, ("water", 10), 500)
    assert worst == 100 and sum(p["max"] for p in parts) == 100
    assert risk.score(WASTE, 0.3, True, ("water", 100), 5)[0] > risk.score(WASTE, 0.3, False, ("green", 900), 5)[0]


def test_normal_bins_are_not_waste():
    assert risk.amount_of([{"label": "garbage_bin", "box": [0, 0, 1, 1]}]) == 0


def test_full_loop(clean):
    r = report(scene(1, waste=True)).json()
    assert r["status"] == "open" and not r["was_merged"]
    url = f"/api/reports/{r['id']}/after"

    clean.found = []
    other = client.post(url, files={"photo": scene(99)}).json()
    assert other["verification"]["result"] == "different_place" and other["status"] == "open"

    clean.found = WASTE
    dirty = client.post(url, files={"photo": scene(1, waste=True, shift=12)}).json()
    assert dirty["verification"]["result"] == "still_dirty" and dirty["status"] == "open"

    clean.found = []
    done = client.post(url, files={"photo": scene(1, shift=12)}).json()
    assert done["verification"]["result"] == "verified" and done["status"] == "cleaned"
    assert client.post(url, files={"photo": scene(1)}).status_code == 409
    assert client.get("/api/stats").json()["leaders"] == [{"reporter": "Sam", "points": 30}]


def test_hazard_needs_a_person(clean):
    r = report(scene(1, waste=True), hazard=True).json()
    clean.found = []
    out = client.post(f"/api/reports/{r['id']}/after", files={"photo": scene(1, shift=12)}).json()
    assert out["status"] == "review"
    assert client.post(f"/api/reports/{r['id']}/review", json={"decision": "cleaned"}).json()["status"] == "cleaned"


def test_a_claim_of_danger_alone_sends_no_truck(clean):
    client.post("/api/trucks/mock", json={"company": "city"})
    clean.found = []
    r = report(scene(1), hazard=True).json()
    main.move_trucks()
    assert r["status"] == "review" and r["hazard"]
    assert all(t["report_id"] is None for t in client.get("/api/trucks?company=city").json()["trucks"])
    client.post(f"/api/reports/{r['id']}/review", json={"decision": "open"})
    main.move_trucks()
    assert r["id"] in [t["report_id"] for t in client.get("/api/trucks?company=city").json()["trucks"]]


def test_reports_and_photos_are_limited(monkeypatch):
    phone = {"X-Wallet": "a" * 40}

    def send(k, headers):
        a = client.post("/api/analyze", files={"photo": scene(1)}).json()
        return client.post("/api/reports", json={"photo": a["photo"], "lat": 33.5 + k / 500, "lon": -7.62}, headers=headers).status_code

    codes = [send(k, phone) for k in range(12)]
    assert codes == [200] * 10 + [429] * 2
    assert send(20, {"X-Wallet": "b" * 40}) == 200  # another phone is not affected
    monkeypatch.setattr(limits, "PHOTOS", (15, 600))
    assert [client.post("/api/analyze", files={"photo": scene(1)}).status_code for _ in range(3)] == [200, 200, 429]
    now = time.time()
    monkeypatch.setattr(limits.time, "time", lambda: now + 3601)
    assert send(30, phone) == 200  # an hour later


def test_people_are_hidden_before_a_photo_is_kept(monkeypatch):
    class Hide:
        def hide_photo(self, im):
            return Image.new("RGB", im.size, (0, 0, 255))

    monkeypatch.setattr(main, "people", Hide())
    r = report(scene(1, waste=True)).json()
    done = client.post(f"/api/reports/{r['id']}/after", files={"photo": scene(1)}).json()
    for name in (r["photo"], done["after_photo"]):
        assert Image.open(config.PHOTOS / name).getpixel((5, 5))[2] > 200

    class Broken:
        def hide_photo(self, im):
            raise RuntimeError

    before = set(config.PHOTOS.iterdir())
    monkeypatch.setattr(main, "people", Broken())
    assert client.post("/api/analyze", files={"photo": scene(1)}).status_code == 503
    assert set(config.PHOTOS.iterdir()) == before  # nothing was kept


def test_untrained_model_never_verifies(clean):
    clean.trained = False
    r = report(scene(1, waste=True)).json()
    clean.found = []
    out = client.post(f"/api/reports/{r['id']}/after", files={"photo": scene(1, shift=12)}).json()
    assert out["status"] == "review"


def test_duplicates_merge_only_when_close():
    first = report(scene(1)).json()
    near = report(scene(2), lat=33.56005).json()
    far = report(scene(3), lat=33.562).json()
    assert near["was_merged"] and near["id"] == first["id"] and near["merged"] == 2
    assert not far["was_merged"]


def test_bad_input():
    assert client.post("/api/analyze", files={"photo": ("x.jpg", b"not a photo", "image/jpeg")}).status_code == 415
    bad = {"photo": "../../.env", "lat": 34, "lon": -6}
    assert client.post("/api/reports", json=bad).status_code == 400


def test_nothing_found_goes_to_review(clean):
    clean.found = []
    assert report(scene(4)).json()["status"] == "review"


def test_exif_location_is_removed():
    im, buf = Image.new("RGB", (80, 80)), io.BytesIO()
    exif = Image.Exif()
    exif[0x010E] = "secret"
    im.save(buf, "JPEG", exif=exif)
    name = client.post("/api/analyze", files={"photo": ("a.jpg", buf.getvalue(), "image/jpeg")}).json()["photo"]
    assert not Image.open(main.config.PHOTOS / name).getexif()


def stops(n, seed):
    rnd = random.Random(seed)
    return [
        {"id": i, "lat": 34 + rnd.uniform(-0.03, 0.03), "lon": -6.8 + rnd.uniform(-0.03, 0.03),
         "score": rnd.randint(10, 95), "load": rnd.randint(20, 150)}
        for i in range(n)
    ]


def test_route_serves_every_stop_once_within_capacity():
    depot = {"lat": 34.0, "lon": -6.8}
    s = stops(20, 1)
    p = routing.plan(depot, s, 2)
    ids = [leg["id"] for t in p["trucks"] for leg in t["legs"] if "id" in leg]
    assert sorted(ids) == list(range(20))
    load = {x["id"]: x["load"] for x in s}
    for t in p["trucks"]:
        total = 0
        for leg in t["legs"]:
            total = 0 if leg.get("depot") else total + load[leg["id"]]
            assert total <= routing.config.TRUCK_CAPACITY_KG
    assert routing.plan(depot, [], 2)["ours"]["km"] == 0


def test_route_is_close_to_the_true_best():
    depot = {"lat": 34.0, "lon": -6.8}
    for seed in range(5):
        s = stops(7, seed)
        ours = routing.total(depot, routing.optimize(depot, s, 1))
        best = min(routing.total(depot, [list(p)]) for p in itertools.permutations(s))
        assert ours <= best * 1.05


def test_route_beats_nearest_stop():
    depot = {"lat": 34.0, "lon": -6.8}
    gains = []
    for seed in range(8):
        s = stops(15, seed)
        base = routing.total(depot, routing.nearest_first(depot, s, 2))
        gains.append(1 - routing.total(depot, routing.optimize(depot, s, 2)) / base)
    assert min(gains) >= 0 and sum(gains) / len(gains) > 0.05


def test_same_sticker_on_another_bin_is_not_accepted(tmp_path):
    """Two places with the same bin model: only a person may accept, never the AI alone."""
    box = [{"label": "overflow", "detail": "overflow", "conf": 0.9, "box": [0.25, 0.25, 0.5, 0.5]}]
    clean_bin = [{**box[0], "label": "garbage_bin"}]
    sticker = cv2.imdecode(np.frombuffer(scene(50)[1], np.uint8), 1)[150:450, 200:600]
    paths = []
    for seed in (7, 8):
        im = cv2.imdecode(np.frombuffer(scene(seed)[1], np.uint8), 1)
        im[150:450, 200:600] = sticker
        paths.append(tmp_path / f"{seed}.jpg")
        cv2.imwrite(str(paths[-1]), im)
    assert verify(*paths, box, clean_bin)["result"] == "review"


def test_report_without_before_photo_never_accepts_a_cleanup(clean):
    with db.connect() as con:
        rid = db.insert(con, lat=33.56, lon=-7.62, status="open", hazard=0, note="", reporter="", detections=WASTE, amount=0.3, simulated=1)
    clean.found = []
    assert client.post(f"/api/reports/{rid}/after", files={"photo": scene(1)}).status_code == 409
    assert client.get("/api/reports").json()[0]["status"] == "open"


def test_live_demo_serves_every_report_and_hides_nothing():
    s = client.get("/api/simulation?seed=500003&reports=12").json()
    ids = {j["id"] for j in s["jobs"]}
    for run in s["runs"]:
        assert sorted(l["action"] for l in run["trace"] if l["action"] != -1) == sorted(ids)
        release = {j["id"]: j["release"] for j in s["jobs"]}
        assert all(l["depart"] >= release[l["action"]] for l in run["trace"] if l["action"] != -1)
    assert client.get("/api/simulation?seed=3").status_code == 422  # training cities are not for demos


def test_nature_data_covers_the_demo_city_only():
    from app.geo import Nature

    nature = Nature()
    kind, distance = nature.nearest(33.6085, -7.6327)  # Hassan II Mosque, built at the sea
    assert kind == "water" and distance < 400
    assert nature.nearest(48.85, 2.35) is None  # Paris: outside the downloaded area


def test_each_place_has_one_owner():
    tram = places.PLACES["tram-la-resistance"]
    r = report(scene(1), place=tram["id"]).json()
    assert (r["company"], r["place_name"]) == ("tram", "La Résistance")
    gps = report(scene(2), lat=tram["lat"], lon=tram["lon"]).json()  # no QR code, but standing at the stop
    assert gps["was_merged"] and gps["id"] == r["id"]
    street = report(scene(3)).json()
    assert street["company"] == "city"
    assert [x["id"] for x in client.get("/api/reports?company=tram").json()] == [r["id"]]
    assert client.get("/api/stats?company=bus").json()["open"] == 0
    client.post("/api/trucks/mock", json={"company": "city"})
    main.move_trucks()
    assert {t["report_id"] for t in fleet()} == {None, street["id"]}  # city trucks do not clean for the tram company
    a = client.post("/api/analyze", files={"photo": scene(5)}).json()["photo"]
    assert client.post("/api/reports", json={"photo": a, "place": "nowhere"}).status_code == 404
    assert client.post("/api/reports", json={"photo": a}).status_code == 400


def camera(what, photo, found, key="secret"):
    return client.post(
        f"/api/cameras/tram-la-resistance/{what}", files={"photo": photo},
        data={"detections": json.dumps(found)}, headers={"X-Camera-Key": key},
    )


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(config, "CAMERA_KEY", "secret")


def test_camera_reports_once_and_confirms_the_cleanup(key):
    first = camera("waste", scene(1, waste=True), WASTE).json()
    assert first["status"] == "open" and camera("waste", scene(1, waste=True), WASTE).json() == first
    r = client.get("/api/reports").json()[0]
    assert (r["source"], r["company"], r["reporter"]) == ("camera", "tram", "")
    assert report(scene(2), place="tram-la-resistance").json()["was_merged"]
    assert camera("clean", scene(1), []).json()["status"] == "cleaned"
    assert client.get("/api/stats").json()["leaders"] == []  # the camera found it, so nobody wins points
    assert camera("waste", scene(1, waste=True), WASTE).json()["report"] != first["report"]


def test_camera_confirms_a_citizen_report_and_the_citizen_wins(key):
    r = report(scene(8), place="tram-la-resistance").json()
    assert camera("waste", scene(1, waste=True), WASTE).json()["report"] == r["id"]
    assert camera("clean", scene(1), []).json()["status"] == "cleaned"
    assert client.get("/api/stats").json()["leaders"] == [{"reporter": "Sam", "points": 30}]


def test_blocked_or_moved_camera_is_not_a_cleanup(key):
    black = ("b.jpg", cv2.imencode(".jpg", np.full((600, 800, 3), 12, np.uint8))[1].tobytes(), "image/jpeg")
    for after in (black, scene(77), scene(1, waste=True)):  # covered, moved, waste still there but missed by the AI
        camera("waste", scene(1, waste=True), WASTE)
        assert camera("clean", after, []).json()["status"] == "review"
        with db.connect() as con:
            con.execute("DELETE FROM reports")


def test_emptied_bin_is_clean_but_a_missed_one_is_not(key):
    full = [{"label": "overflow", "conf": 0.9, "box": [0.3, 0.3, 0.3, 0.5]}]
    camera("waste", scene(1), full)
    assert camera("clean", scene(1), [{**full[0], "label": "garbage_bin"}]).json()["status"] == "cleaned"
    camera("waste", scene(1), full)
    assert camera("clean", scene(1), []).json()["status"] == "review"


def test_rejected_alarm_does_not_come_back_until_the_place_changes(key):
    rid = camera("waste", scene(1, waste=True), WASTE).json()["report"]
    with db.connect() as con:
        con.execute("UPDATE reports SET status='rejected'")
    assert camera("waste", scene(1, waste=True), WASTE).json() == {"report": rid, "status": "rejected"}


def test_only_known_cameras_are_accepted(key, monkeypatch):
    assert camera("waste", scene(1), WASTE, key="wrong").status_code == 401
    assert camera("waste", scene(1), [{"label": "cat", "conf": 1, "box": [0, 0, 1, 1]}]).status_code == 422
    monkeypatch.setattr(config, "CAMERA_KEY", "")
    assert camera("waste", scene(1), WASTE).status_code == 401  # no key set, and not from this computer


def test_camera_waits_before_believing():
    from camera import Memory

    def run(pattern):
        m = Memory(10)
        for t, d in enumerate(pattern):
            m.add(t, d)
        return m.sure()

    assert run([True] * 5) is None  # too early
    assert run([True] * 12) is True
    assert run([False] * 12 + [True] * 4) is None  # a bag put down for a moment
    assert run([True] * 5 + [False] + [True] * 6) is True  # one missed image
    assert run([True] * 12 + [False] * 12) is False
    m = Memory(10)
    for t in range(200):
        m.add(t, False)
    assert len(m.checks) <= 13


def test_old_database_keeps_its_reports(tmp_path, monkeypatch):
    import sqlite3

    monkeypatch.setattr(config, "DB", tmp_path / "old.db")
    con = sqlite3.connect(config.DB)
    con.execute(db.SCHEMA.split(";")[0])
    con.execute(
        "INSERT INTO reports (created,lat,lon,status,hazard,note,reporter,detections,amount)"
        " VALUES (1,33.56,-7.62,'open',0,'','','[]',0.2)"
    )
    con.commit()
    con.close()
    assert [r["company"] for r in client.get("/api/reports").json()] == ["city"]


ME, OTHER = {"X-Wallet": "a" * 40}, {"X-Wallet": "b" * 40}


def report_as(wallet, seed, name="Sam", **kw):
    a = client.post("/api/analyze", files={"photo": scene(seed)}).json()
    return client.post("/api/reports", json={"photo": a["photo"], "reporter": name, **kw}, headers=wallet).json()


def clean_up(rid):
    with db.connect() as con:
        main.close(con, main.get(con, rid))


def points(wallet):
    b = client.get("/api/wallet", headers=wallet).json()
    return b["points"], b["waiting"]


def test_points_count_only_when_the_place_is_clean():
    r = report_as(ME, 1, lat=33.56, lon=-7.62)
    assert r["promised"] == 30 and "wallet" not in r and points(ME) == (0, 30)
    assert report_as(OTHER, 2, lat=33.56, lon=-7.62)["promised"] == 2
    assert report_as(ME, 3, lat=33.56, lon=-7.62)["promised"] == 0  # confirming oneself
    assert client.get("/api/stats").json()["leaders"] == []
    clean_up(r["id"])
    assert points(ME) == (30, 0) and points(OTHER) == (2, 0)
    report_as(OTHER, 4, lat=33.565, lon=-7.63)  # the nickname "Sam" again, from another phone
    assert points(ME) == (30, 0)


def test_rejected_report_gives_nothing(clean):
    clean.found = []
    r = report_as(ME, 1, lat=33.56, lon=-7.62)
    assert points(ME) == (0, 30)
    client.post(f"/api/reports/{r['id']}/review", json={"decision": "rejected"})
    assert points(ME) == (0, 0)


def test_daily_limits():
    stop = report_as(ME, 1, place="tram-la-resistance")
    clean_up(stop["id"])
    assert report_as(ME, 2, place="tram-la-resistance")["promised"] == 0  # same stop, same day
    got = [report_as(ME, 10 + k, lat=33.55 - k * 0.002, lon=-7.62)["promised"] for k in range(6)]
    assert [bool(g) for g in got] == [True] * 4 + [False] * 2


def test_free_ride_is_paid_once_and_used_once(monkeypatch):
    assert client.post("/api/tickets", json={"company": "tram"}, headers=ME).status_code == 409
    for k in range(3):
        clean_up(report_as(ME, k, lat=33.55 - k * 0.002, lon=-7.62)["id"])
    b = client.post("/api/tickets", json={"company": "tram"}, headers=ME).json()
    assert b["points"] == 0 and len(b["tickets"]) == 1
    assert client.post("/api/tickets", json={"company": "tram"}, headers=ME).status_code == 409
    code = {"code": b["tickets"][0]["code"]}
    assert client.get("/api/wallet", headers=OTHER).json()["tickets"] == []
    assert client.post("/api/tickets/look", json=code).json()["used"] is None
    assert client.post("/api/tickets/use", json=code).status_code == 200
    assert client.post("/api/tickets/use", json=code).status_code == 409
    assert client.post("/api/tickets/use", json={"code": "nope"}).status_code == 404
    assert client.get("/api/stats").json()["leaders"][0]["points"] == 90  # spending does not lower the ranking


def test_monthly_limit_keeps_the_points(monkeypatch):
    monkeypatch.setattr("app.rewards.MONTHLY_TICKETS", 0)
    for k in range(3):
        clean_up(report_as(ME, k, lat=33.55 - k * 0.002, lon=-7.62)["id"])
    assert client.post("/api/tickets", json={"company": "bus"}, headers=ME).status_code == 409
    assert points(ME) == (90, 0)


def test_qr_codes_only_open_this_app():
    r = client.get("/api/qr.svg", params={"path": "/#/report?place=tram-la-resistance"})
    assert r.status_code == 200 and b"<svg" in r.content
    for bad in ("https://evil.example", "/#/report?x=<script>", "//evil.example/#/a?b"):
        assert client.get("/api/qr.svg", params={"path": bad}).status_code == 422
    assert client.get("/api/places?company=tram&q=résis").json()[0]["id"] == "tram-la-resistance"


def test_month_summary_counts_and_keeps_simulated_apart():
    at = lambda *t: time.mktime((*t, 0, 0, 0, 0, -1))
    stop = next(p for p in places.STOPS if p["company"] == "tram")
    base = dict(lat=stop["lat"], lon=stop["lon"], place=stop["id"], hazard=0, note="", reporter="", photo=None, detections=WASTE, amount=0.5)
    ok = json.dumps({"result": "verified", "message": ""})
    with db.connect() as con:
        add = lambda **kw: db.insert(con, **{**base, "company": "tram", **kw})
        add(status="cleaned", created=at(2026, 3, 2, 8), closed=at(2026, 3, 2, 12), verification=ok, source="camera")
        add(status="cleaned", created=at(2026, 3, 31, 20), closed=at(2026, 4, 1, 6), verification=ok)
        add(status="cleaned", created=at(2026, 3, 5, 8), closed=at(2026, 3, 5, 18), simulated=1)
        add(status="open", created=at(2026, 2, 20, 8))
        add(status="rejected", created=at(2026, 3, 4, 8))
        add(status="open", created=at(2026, 3, 4, 8), company="bus")
    d = client.get("/api/summary?company=tram&year=2026&month=3").json()
    assert (d["reported"], d["by_camera"], d["cleaned"], d["median_hours"], d["left"]) == (3, 1, 2, 7.0, 2)
    assert d["proof"] == {"ai": 1, "person": 0, "simulated": 1} and (d["simulated"], d["total"]) == (1, 4)
    assert len(d["days"]) == 31 and d["days"][1] == {"day": 2, "reported": 1, "cleaned": 1} and d["days"][30]["reported"] == 1
    assert d["worst"] == [{"name": stop["name"], "reports": 3, "open": 0}] and d["late"] is None
    now = time.localtime()
    assert client.get(f"/api/summary?company=tram&year={now.tm_year}&month={now.tm_mon}").json()["late"] == 1
    assert client.get("/api/summary?company=tram&year=2026&month=12").status_code == 200
    assert client.get("/api/summary?company=tram&year=2026&month=13").status_code == 422


def person(host="127.0.0.1"):
    """A separate browser, with its own cookies."""
    return TestClient(main.app, client=(host, 50000))


def sign_up(who, email, **kw):
    return who.post("/api/register", json={"name": "Sam", "email": email, "password": "a good password", **kw})


def test_accounts_close_each_space():
    rid = report_as(ME, 1, place="tram-la-resistance")["id"]
    assert client.get("/api/admin").status_code == 200  # open until the first admin exists
    boss, worker, citizen, far = person(), person(), person(), person("10.0.0.9")
    assert sign_up(far, "x@x.ma", admin=True).status_code == 403  # only on the server's own computer
    assert sign_up(boss, "Boss@City.ma", admin=True).json()["role"] == "admin"
    assert sign_up(person(), "second@x.ma", admin=True).status_code == 403
    assert sign_up(citizen, "sam@x.ma", role="admin").json()["role"] == "citizen"  # nobody picks their own role
    assert sign_up(person(), "SAM@x.ma").status_code == 409

    for path in ("reports?company=tram", "reports", "stats?company=tram", "cameras?company=tram", "summary?company=tram&year=2026&month=3", "trucks?company=tram", "admin", "team"):
        assert client.get("/api/" + path).status_code == 401, path
        assert citizen.get("/api/" + path).status_code == 403, path
        assert boss.get("/api/" + path).status_code == 200, path

    assert citizen.post("/api/team", json={"name": "Me", "email": "me@x.ma", "role": "admin"}).status_code == 403
    link = boss.post("/api/team", json={"name": "Driver", "email": "driver@tram.ma", "role": "tram"}).json()["path"]
    code = link.split("code=")[1]
    assert worker.post("/api/login", json={"email": "driver@tram.ma", "password": ""}).status_code == 401  # not accepted yet
    assert worker.post("/api/invite", json={"code": code, "password": "another password"}).json()["role"] == "tram"
    assert person().post("/api/invite", json={"code": code, "password": "stolen password"}).status_code == 404  # works once
    assert worker.get("/api/reports?company=tram").status_code == 200
    assert worker.get("/api/reports?company=bus").status_code == 403 and worker.get("/api/admin").status_code == 403
    assert client.post(f"/api/reports/{rid}/after", files={"photo": scene(1)}).status_code == 401
    assert worker.post(f"/api/reports/{rid}/move", json={"company": "bus"}).status_code == 403
    assert boss.post(f"/api/reports/{rid}/move", json={"company": "bus"}).json()["company"] == "bus"
    assert worker.post(f"/api/reports/{rid}/review", json={"decision": "open"}).status_code == 403
    assert report_as(OTHER, 2, lat=33.55, lon=-7.62)["id"]  # reporting never needs an account

    people = boss.get("/api/team").json()["people"]
    assert "password" not in people[0] and "wallet" not in people[0]
    driver = next(a for a in people if a["role"] == "tram")
    assert boss.post(f"/api/team/{driver['id']}/remove").status_code == 200
    assert worker.get("/api/reports?company=tram").status_code == 401  # the open session ends at once
    worker.cookies.clear()
    boss.post("/api/logout")
    assert boss.get("/api/admin").status_code == 401


def test_passwords_are_protected():
    a = person()
    assert sign_up(a, "sam@x.ma", password="short").status_code == 422 and sign_up(a, "no email").status_code == 422
    sign_up(a, "sam@x.ma")
    with db.connect() as con:
        row = con.execute("SELECT * FROM accounts").fetchone()
        stored = con.execute("SELECT code FROM sessions").fetchone()["code"]
    assert "good" not in row["password"] and stored != a.cookies["session"]
    assert "HttpOnly" in a.post("/api/login", json={"email": " SAM@x.ma", "password": "a good password"}).headers["set-cookie"]
    for _ in range(10):
        assert person().post("/api/login", json={"email": "sam@x.ma", "password": "guess"}).status_code == 401
    assert person("10.0.0.7").post("/api/login", json={"email": "sam@x.ma", "password": "a good password"}).status_code == 429


def test_points_follow_the_account():
    phone, new_phone = person(), person()
    rid = report_as(ME, 1, place="tram-la-resistance")["id"]
    clean_up(rid)
    phone.post("/api/register", json={"name": "Sam", "email": "sam@x.ma", "password": "a good password"}, headers=ME)
    assert phone.get("/api/wallet", headers=ME).json()["points"] == 30
    assert client.get("/api/wallet", headers=ME).json()["points"] == 0  # after logging out, the phone alone gives nothing
    new_phone.post("/api/login", json={"email": "sam@x.ma", "password": "a good password"}, headers=OTHER)
    assert new_phone.get("/api/wallet", headers=OTHER).json()["points"] == 30
    assert [r["id"] for r in new_phone.get("/api/mine", headers=OTHER).json()] == [rid]
    assert new_phone.post("/api/me/delete", json={"email": "sam@x.ma", "password": "wrong"}).status_code == 401
    assert new_phone.post("/api/me/delete", json={"email": "sam@x.ma", "password": "a good password"}).status_code == 200
    assert phone.get("/api/me").json()["account"] is None
    with db.connect() as con:
        left = con.execute("SELECT wallet, reporter FROM reports WHERE id=?", (rid,)).fetchone()
    assert tuple(left) == ("", "")


def test_citizen_follows_only_their_own_reports():
    rid = report_as(ME, 1, place="tram-la-resistance")["id"]
    report_as(OTHER, 2, lat=33.55, lon=-7.62)
    mine = client.get("/api/mine", headers=ME).json()
    assert [(r["id"], r["status"], r["points"], r["pending"]) for r in mine] == [(rid, "open", 30, True)]
    assert "reporter" not in mine[0] and "wallet" not in mine[0]
    assert len(client.get("/api/mine", headers=OTHER).json()) == 1 and client.get("/api/mine").json() == []
    clean_up(rid)
    assert client.get("/api/mine", headers=ME).json()[0]["pending"] is False
    a = client.get("/api/admin").json()
    tram = next(c for c in a["companies"] if c["id"] == "tram")
    assert tram["cleaned"] == 1 and tram["waiting"] == 0 and a["points"]["won"] == 30


def fleet(company="city"):
    return client.get(f"/api/trucks?company={company}").json()["trucks"]


def test_closest_truck_is_sent_and_free_only_when_the_place_is_clean(clean):
    assert len(client.post("/api/trucks/mock", json={"company": "city"}).json()["trucks"]) == 2
    assert client.post("/api/trucks/mock", json={"company": "city"}).status_code == 409
    main.move_trucks()
    assert [t["state"] for t in fleet()] == ["free", "free"]
    far, near = trucks.MOCK_STARTS["city"]
    rid = report(scene(1, waste=True), lat=near[0] + 0.005, lon=near[1]).json()["id"]
    main.move_trucks()
    one, two = fleet()
    assert one["state"] == "free" and (two["state"], two["report_id"]) == ("driving", rid) and "Closest free truck" in two["why"]
    assert fleet("tram") == []
    # It drives, arrives, and stays until the cleanup is accepted.
    main.move_trucks(time.time() + 600)
    assert fleet()[1]["state"] == "arrived"
    main.move_trucks(time.time() + 9000)
    assert fleet()[1]["report_id"] == rid
    clean.found = []
    assert client.post(f"/api/reports/{rid}/after", files={"photo": scene(1, shift=6)}).json()["status"] == "cleaned"
    main.move_trucks(time.time() + 9001)
    assert fleet()[1]["state"] == "free" and fleet()[1]["load_kg"] > 0


def test_one_free_truck_asks_the_policy(clean, monkeypatch):
    client.post("/api/trucks/mock", json={"company": "city"})
    ids = [report(scene(k, waste=True), lat=33.55 + k / 100, lon=-7.62).json()["id"] for k in range(4)]
    asked = []
    monkeypatch.setattr(trucks.live, "driver", lambda: ("test", lambda city: asked.append(city) or max(city.actions)))
    main.move_trucks()
    assert len({t["report_id"] for t in fleet()} & set(ids)) == 2  # two trucks, two different places
    client.post(f"/api/trucks/{fleet()[1]['id']}/remove")
    with db.connect() as con:
        con.execute("UPDATE reports SET status='cleaned' WHERE id=?", (fleet()[0]["report_id"],))
    asked.clear()
    main.move_trucks()
    assert len(asked) == 1 and len(asked[0].pending) == 3
    assert "chosen by the AI" in fleet()[0]["why"]


def test_full_truck_empties_first(clean):
    client.post("/api/trucks/mock", json={"company": "city"})
    with db.connect() as con:
        con.execute("UPDATE trucks SET load=599")
    rid = report(scene(1, waste=True)).json()["id"]
    main.move_trucks()
    assert {t["state"] for t in fleet()} == {"depot"}
    main.move_trucks(time.time() + 3600)
    assert [t["report_id"] for t in fleet()].count(rid) == 1 and {t["load_kg"] for t in fleet()} == {0}


def test_real_truck_gps_needs_its_key_or_an_employee():
    new = client.post("/api/trucks", json={"company": "bus", "name": "Bus team", "lat": 33.56, "lon": -7.62}).json()
    boss, device = person(), person("10.0.0.9")
    sign_up(boss, "boss@x.ma", admin=True)
    url, here = f"/api/trucks/{new['id']}/gps", {"lat": 33.57, "lon": -7.63}
    assert device.post(url, json=here).status_code == 401
    assert device.post(url, json=here, headers={"X-Truck-Key": "wrong"}).status_code == 401
    assert device.post(url, json=here, headers={"X-Truck-Key": new["key"]}).status_code == 200
    assert boss.post(url, json=here).status_code == 200 and boss.post(url, json={"lat": 133, "lon": 0}).status_code == 422
    t = boss.get("/api/trucks?company=bus").json()["trucks"][0]
    assert (t["lat"], t["state"], "key" in t) == (33.57, "free", False)
    with db.connect() as con:  # an old position is not trusted
        con.execute("UPDATE trucks SET seen=seen-3600")
    rid = report(scene(1, waste=True), place="bus-vehicle-7").json()["id"]
    main.move_trucks()
    t = boss.get("/api/trucks?company=bus").json()["trucks"][0]
    assert (t["state"], t["report_id"]) == ("lost", None)
    assert device.post(url, json=here, headers={"X-Truck-Key": new["key"]}).status_code == 200
    main.move_trucks()
    assert boss.get("/api/trucks?company=bus").json()["trucks"][0]["report_id"] == rid
    assert device.post(f"/api/trucks/{new['id']}/remove").status_code == 401


def test_trucks_ignore_simulated_reports():
    client.post("/api/trucks/mock", json={"company": "city"})
    with db.connect() as con:
        db.insert(con, lat=33.56, lon=-7.62, status="open", hazard=0, note="", reporter="", photo=None, detections=WASTE, amount=0.3, simulated=1)
    main.move_trucks()
    assert {t["state"] for t in fleet()} == {"free"}
