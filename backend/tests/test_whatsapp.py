"""The WhatsApp bot, with messages signed as Twilio signs them. Only Twilio's own server is replaced:
the photo download runs for real up to the network, because that is where the first version failed."""
import itertools
import re
from html import unescape

import httpx
import pytest
from test_app import Fake, NoPeople, scene
from fastapi.testclient import TestClient

from app import config, db, limits, main, places, whatsapp

client = TestClient(main.app)
MEDIA = "https://api.twilio.com/2010-04-01/Accounts/AC1/Messages/MM1/Media/ME1"
sid = itertools.count()


@pytest.fixture(autouse=True)
def bot(monkeypatch):
    with db.connect() as con:
        for t in ("reports", "points", "tickets", "accounts", "sessions", "trucks", "whatsapp", "whatsapp_answers"):
            con.execute(f"DELETE FROM {t}")
    limits._seen.clear()
    fake = Fake()
    monkeypatch.setattr(main, "detector", fake)
    monkeypatch.setattr(main, "people", NoPeople())
    monkeypatch.setattr(config, "TWILIO_ACCOUNT", "AC1")
    monkeypatch.setattr(config, "TWILIO_TOKEN", "test")
    monkeypatch.setattr(config, "PUBLIC_URL", "https://houmti.example")
    fake.asked = []

    def twilio(request):
        fake.asked.append(request)
        if request.url.host == "api.twilio.com":  # Twilio sends the photo from another address
            return httpx.Response(307, headers={"Location": "https://media.example/photo"})
        return httpx.Response(200, content=scene(1, waste=True)[1])

    monkeypatch.setattr(whatsapp, "http", httpx.Client(transport=httpx.MockTransport(twilio), follow_redirects=True))
    return fake


def post(form, signed=True):
    s = whatsapp.signature("https://houmti.example/api/whatsapp", form.items()) if signed else "wrong"
    return client.post("/api/whatsapp", data=form, headers={"X-Twilio-Signature": s})


def say(body="", phone="+212600000000", **more):
    r = post({"From": f"whatsapp:{phone}", "Body": body, "NumMedia": "0", "MessageSid": f"SM{next(sid)}", **more})
    assert r.status_code == 200, r.text
    return unescape(re.search("<Message>(.*)</Message>", r.text, re.S)[1])


def photo(url=MEDIA, **more):
    return say(NumMedia="1", MediaUrl0=url, MediaContentType0="image/jpeg", **more)


def position(lat, lon, **more):
    return say(Latitude=str(lat), Longitude=str(lon), **more)


def only():
    return client.get("/api/reports").json()[0]


def test_signature_follows_twilios_published_example(monkeypatch):
    monkeypatch.setattr(config, "TWILIO_TOKEN", "12345")
    form = {"CallSid": "CA1234567890ABCDE", "Caller": "+14158675310", "Digits": "1234", "From": "+14158675310", "To": "+18005551212"}
    assert whatsapp.signature("https://example.com/myapp.php?foo=1&bar=2", form.items()) == "L/OH5YylLD5NRKLltdqwSvS0BnU="


def test_from_photo_to_verified_cleanup_and_points(bot):
    assert "Bonjour" in say("bonjour")
    assert "trouvé des déchets" in photo()
    assert "authorization" in bot.asked[0].headers and "authorization" not in bot.asked[1].headers
    assert "City of Casablanca" in position(33.5000, -7.7000)
    done = say("Oui")
    r = only()
    assert f"n°{r['id']}" in done and "+30 points" in done
    assert (r["status"], r["source"], r["company"], r["place"], r["reporter"]) == ("open", "whatsapp", "city", None, "")
    assert client.get("/photos/" + r["photo"]).status_code == 200
    assert "en attente" in say(f"statut {r['id']}") and "0 points" in say("points")
    bot.found = []
    after = client.post(f"/api/reports/{r['id']}/after", files={"photo": scene(1, shift=12)}).json()
    assert after["status"] == "cleaned"
    assert "nettoyé" in say("statut") and "30 points" in say("points")


def test_stops_by_position_and_by_name():
    stop = next(p for p in places.STOPS if p["company"] == "tram" and len([q for q in places.STOPS if p["name"].lower() in q["name"].lower()]) == 1)
    photo()
    assert "Casatramway" in position(stop["lat"], stop["lon"])
    say("oui")
    assert only()["place"] == stop["id"]
    photo(phone="+212611111111")
    assert "Je ne connais pas" in say("zzzz", phone="+212611111111")
    assert "Plusieurs" in say("hay", phone="+212611111111")
    assert stop["name"] in say(stop["name"].upper(), phone="+212611111111")
    assert "déjà signalé" in say("oui", phone="+212611111111")
    assert only()["merged"] == 2


def test_only_twilio_can_write(monkeypatch):
    form = {"From": "whatsapp:+212600000000", "Body": "statut", "MessageSid": "SM"}
    assert post(form, signed=False).status_code == 403
    assert client.post("/api/whatsapp", data=form).status_code == 403
    assert client.post("/api/whatsapp", data=form, headers={"X-Twilio-Signature": "é".encode()}).status_code == 403
    monkeypatch.setattr(config, "TWILIO_TOKEN", "")
    assert post(form).status_code == 503


@pytest.mark.parametrize("url", ["file:///C:/secret.jpg", "http://127.0.0.1/x", "https://api.twilio.com.evil.example/2010-04-01/Accounts/AC1/x", "https://api.twilio.com/2010-04-01/Accounts/AC2/x", ""])
def test_no_other_address_is_opened(bot, url):
    assert "pas pu lire" in photo(url)
    assert bot.asked == []


def test_people_see_only_their_own_reports_and_no_number_is_stored():
    photo(), position(33.5, -7.7), say("oui")
    rid = only()["id"]
    assert "Je ne trouve pas" in say(f"statut {rid}", phone="+212622222222")
    assert "n°" in say("statut")
    assert "Je ne trouve pas" in say("statut abc")
    assert b"212600000000" not in config.DB.read_bytes()


def test_a_message_delivered_twice_counts_once(bot):
    photo(), position(33.5, -7.7)
    first = say("oui", MessageSid="SAME")
    assert say("oui", MessageSid="SAME") == first
    assert len(client.get("/api/reports").json()) == 1


def test_wrong_input_is_answered():
    assert "Envoyez d'abord une photo" in say("oui")
    photo()
    for lat, lon in (("nan", "nan"), (999, 999), (48.85, 2.35), ("x", "y")):
        assert "Où est-ce" in position(lat, lon)
    assert "Où est-ce" in say("oui")
    assert "annulé" in say("non") and "d'abord une photo" in say("oui")
    assert "que les photos" in say(NumMedia="1", MediaUrl0=MEDIA, MediaContentType0="audio/ogg")
    assert client.get("/api/reports").json() == []


def test_nothing_seen_goes_to_a_person_even_when_called_dangerous(bot):
    bot.found = []
    assert "ne vois pas" in photo()
    position(33.5, -7.7)
    assert "personne va vérifier" in say("danger")
    assert only()["status"] == "review" and only()["hazard"]


def test_unreachable_photo_and_limit(monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(whatsapp, "http", httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))))
        assert "encore une fois" in photo()
    monkeypatch.setattr(limits, "PHOTOS", (1, 600))
    photo()
    assert "Trop de messages" in photo()


def test_points_buy_a_ticket(bot):
    assert "Pas de billet" in say("billet tram") and "billet bus" in say("billet avion")
    for k in range(3):
        photo(), position(33.5 + k / 100, -7.7), say("oui")
    with db.connect() as con:
        con.execute("UPDATE points SET pending=0")
    link = re.search(r"https://houmti\.example(/api/qr\.svg\S+)", say("billet tram"))[1]
    assert client.get(link).headers["content-type"].startswith("image/svg")
    assert "0 points" in say("points")
