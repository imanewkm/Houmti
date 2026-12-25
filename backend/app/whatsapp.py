"""Report waste by WhatsApp, through Twilio. The bot speaks French.

Photo, then position (or the name of a stop), then OUI. The report takes the same road as one from the app.
Twilio signs every message with the account's token, so nobody can write in somebody else's name.
The answer travels back in the reply to Twilio, so nothing else has to be sent.

A phone number is never stored: only a fingerprint made with a secret key that stays on this server.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import quote
from xml.sax.saxutils import escape

import httpx
from fastapi import HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from . import config, db, geo, places, rewards

MAX_BYTES = 15_000_000
FORGET = 86400  # an unfinished report is dropped after a day
CITY_RADIUS_M = 40_000
http = httpx.Client(timeout=10, follow_redirects=True)  # the login is not repeated to another host

HELP = (
    "Pour signaler des déchets :\n1. Envoyez une photo.\n2. Envoyez la position (📎 puis Localisation) ou le nom de l'arrêt.\n"
    "3. Répondez *OUI*.\n\n*statut* : vos signalements\n*points* : vos points\n*annuler* : recommencer"
)
HELLO = "Bonjour, ici Houmti. Envoyez-moi la photo d'un déchet ou d'une poubelle qui déborde.\n\n" + HELP
WHERE = "Où est-ce ? Envoyez la position (📎 puis Localisation) ou écrivez le nom de l'arrêt."
SURE = "Répondez *OUI* pour envoyer, *DANGER* si ce sont des déchets dangereux (piles, produits chimiques, médical), ou *NON* pour annuler."
STATUS = {"open": "en attente de nettoyage", "review": "une personne vérifie", "cleaned": "nettoyé ✅", "rejected": "refusé"}


def signature(url, form):
    """Twilio's rule: the address, then every field name and value in alphabetical order."""
    text = url + "".join(k + v for k, v in sorted(form))
    return base64.b64encode(hmac.new(config.TWILIO_TOKEN.encode(), text.encode(), hashlib.sha1).digest()).decode()


def secret_of(phone):
    """The wallet secret of this phone number. Without the key file, a number cannot be guessed back."""
    file = config.DATA / "whatsapp.key"
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        try:
            with file.open("x") as f:
                f.write(secrets.token_hex(32))
        except FileExistsError:
            pass
    return hmac.new(file.read_text().encode(), phone.encode(), hashlib.sha256).hexdigest()


def download(url):
    """Only photos of our own Twilio account: the server never opens an address chosen by somebody else."""
    if not url.startswith(f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_ACCOUNT}/"):
        raise HTTPException(422, "Unknown photo address.")
    raw = b""
    with http.stream("GET", url, auth=(config.TWILIO_ACCOUNT, config.TWILIO_TOKEN)) as r:
        r.raise_for_status()
        for part in r.iter_bytes():
            raw += part
            if len(raw) > MAX_BYTES:
                raise HTTPException(413, "Photo is larger than 15 MB.")
    return raw


def load(con, wallet):
    row = con.execute("SELECT * FROM whatsapp WHERE wallet=?", (wallet,)).fetchone()
    return json.loads(row["draft"]) if row and time.time() - row["updated"] < FORGET else {}


def save(con, wallet, draft):
    con.execute(
        "INSERT INTO whatsapp (wallet, draft, updated) VALUES (?,?,?) ON CONFLICT(wallet) DO UPDATE SET draft=excluded.draft, updated=excluded.updated",
        (wallet, json.dumps(draft), time.time()),
    )


def find_stop(text):
    """The stop with this name, or a sentence that says why there is not exactly one."""
    found = [p for c in places.COMPANIES for p in places.search(c, text)] if len(text) >= 3 else []
    exact = [p for p in found if p["name"].lower() == text.lower()]
    if len(exact or found) == 1:
        return (exact or found)[0], ""
    if not found:
        return None, "Je ne connais pas cet arrêt. " + WHERE
    names = "\n".join(f"- {p['name']} ({p['company_name']})" for p in (exact or found)[:5])
    return None, f"Plusieurs arrêts correspondent :\n{names}\nÉcrivez le nom complet, ou envoyez la position (📎 puis Localisation)."


def answer(form, look, file_report):
    """One message in, one text out."""
    wallet = rewards.fingerprint(secret_of(form["From"]))
    text = form.get("Body", "").strip()
    word = text.lower().strip(" .!")
    with db.connect() as con:
        draft = load(con, wallet)

    def keep(new):
        with db.connect() as con:
            save(con, wallet, new)

    if form.get("NumMedia", "0") != "0":
        if not form.get("MediaContentType0", "").startswith("image/"):
            return "Je ne lis que les photos. " + HELP
        name, found = look(download(form.get("MediaUrl0", "")), "whatsapp " + wallet)
        keep({"photo": name})
        seen = "J'ai trouvé des déchets sur la photo." if any(d["label"] in ("garbage", "overflow") for d in found) \
            else "Je ne vois pas de déchets sur la photo. Vous pouvez l'envoyer quand même, une personne vérifiera."
        return f"{seen}\n{WHERE}"

    if word in ("aide", "help", "?"):
        return HELP
    if word in ("annuler", "non"):
        keep({})
        return "C'est annulé. Envoyez une photo pour un nouveau signalement."
    if word.split(" ")[0] == "statut":
        return status(wallet, word)
    if word == "points":
        return points(wallet)
    if word.split(" ")[0] == "billet":
        return ticket(wallet, word)

    if not draft.get("photo"):
        return HELLO if word in ("", "bonjour", "salut", "salam", "hello", "start", "menu") else "Envoyez d'abord une photo.\n\n" + HELP

    if form.get("Latitude") and form.get("Longitude"):
        try:
            lat, lon = float(form["Latitude"]), float(form["Longitude"])
        except ValueError:
            return WHERE
        if not geo.distance_m(lat, lon, config.CITY_LAT, config.CITY_LON) <= CITY_RADIUS_M:  # also refuses "nan"
            return f"Cette position est en dehors de {config.CITY}. {WHERE}"
        stop = places.at(lat, lon)
        keep({"photo": draft["photo"], "lat": lat, "lon": lon})
        owner = f"{stop['name']}, {places.COMPANIES[stop['company']]['name']}" if stop else places.COMPANIES["city"]["name"]
        return f"Le signalement ira à : {owner}.\n{SURE}"

    placed = "place" in draft or "lat" in draft
    if placed and word in ("oui", "danger"):
        r = file_report(
            photo=draft["photo"], lat=draft.get("lat"), lon=draft.get("lon"), place=draft.get("place"),
            hazard=word == "danger", wallet=wallet, source="whatsapp",
        )
        keep({})
        first = f"Cet endroit était déjà signalé (n°{r['id']}). Votre photo le confirme." if r["was_merged"] \
            else f"Signalement n°{r['id']} enregistré pour {r['company_name']}." + (" Une personne va vérifier la photo." if r["status"] == "review" else "")
        won = f"\n+{r['promised']} points quand l'endroit sera propre." if r["promised"] else ""
        return f"{first}{won}\nÉcrivez *statut {r['id']}* pour le suivre."
    if word in ("oui", "danger"):
        return WHERE

    stop, why = find_stop(text)
    if not stop:
        return SURE if placed else why
    keep({"photo": draft["photo"], "place": stop["id"]})
    return f"Le signalement ira à : {stop['name']}, {stop['company_name']}.\n{SURE}"


def status(wallet, word):
    """Only the person's own reports."""
    wanted = word.replace("statut", "", 1).strip(" n°#")
    with db.connect() as con:
        rows = con.execute(
            """SELECT id, status FROM reports WHERE wallet=?1 OR id IN (SELECT report_id FROM points WHERE wallet=?1)
               ORDER BY id DESC LIMIT 50""", (wallet,),
        ).fetchall()
    if wanted:
        rows = [r for r in rows if str(r["id"]) == wanted]
    if not rows:
        return "Je ne trouve pas ce numéro parmi vos signalements." if wanted else "Vous n'avez pas encore de signalement. Envoyez une photo pour commencer."
    return "\n".join(f"n°{r['id']} : {STATUS[r['status']]}" for r in rows[:5])


def points(wallet):
    with db.connect() as con:
        b = rewards.balance(con, wallet)
    waiting = f" {b['waiting']} autres attendent que les endroits soient propres." if b["waiting"] else ""
    return (
        f"Vous avez {b['points']} points.{waiting}\nUn trajet gratuit coûte {b['price']} points : écrivez *billet tram* ou *billet bus*.\n"
        "C'est un exemple de récompense : ces billets ne sont pas valables dans les vrais véhicules."
    )


def ticket(wallet, word):
    company = word.replace("billet", "", 1).strip()
    if company not in rewards.RIDES:
        return "Écrivez *billet tram* ou *billet bus*."
    try:
        with db.connect() as con:
            code = rewards.buy(con, wallet, company)
    except HTTPException:
        return "Pas de billet pour le moment : il faut assez de points, et chaque entreprise en offre un nombre limité par mois. Écrivez *points* pour voir les vôtres."
    link = f"{config.PUBLIC_URL}/api/qr.svg?path={quote('/#/check?code=' + code, safe='')}"
    return f"Votre billet {places.COMPANIES[company]['name']} (exemple, non valable dans les vrais véhicules). Montrez ce code au contrôleur :\n{link}"


def reply(form, look, file_report):
    """Twilio may deliver a message twice: the second time gets the same answer, and nothing is done again."""
    key = form.get("MessageSid", "")
    with db.connect() as con:
        con.execute("DELETE FROM whatsapp_answers WHERE created<?", (time.time() - FORGET,))
        old = con.execute("SELECT text FROM whatsapp_answers WHERE id=?", (key,)).fetchone()
    if old:
        return old["text"]
    try:
        text = answer(form, look, file_report)
    except HTTPException as err:
        text = {
            429: "Trop de messages en peu de temps. Réessayez plus tard.",
            409: "Cette photo a déjà été envoyée. Envoyez-en une nouvelle.",
        }.get(err.status_code, "Je n'ai pas pu lire cette photo. Envoyez-en une autre.")
    except httpx.HTTPError as err:
        print("WhatsApp photo download failed:", type(err).__name__)
        text = "Je n'ai pas pu recevoir la photo. Envoyez-la encore une fois."
    with db.connect() as con:
        con.execute("INSERT OR IGNORE INTO whatsapp_answers (id, text, created) VALUES (?,?,?)", (key, text, time.time()))
    return text


def routes(app, look, file_report):
    """look: reads, checks and keeps one photo. file_report: the same function the app uses."""

    @app.post("/api/whatsapp")
    async def incoming(request: Request):
        if not (config.TWILIO_ACCOUNT and config.TWILIO_TOKEN and config.PUBLIC_URL):
            raise HTTPException(503, "WhatsApp is not set up on this server.")
        fields = [(k, v) for k, v in (await request.form()).multi_items() if isinstance(v, str)]
        given = request.headers.get("x-twilio-signature", "")
        if not hmac.compare_digest(signature(config.PUBLIC_URL + "/api/whatsapp", fields).encode(), given.encode()):
            raise HTTPException(403, "This message does not come from Twilio.")
        form = dict(fields)
        if not form.get("From") or not form.get("MessageSid"):
            raise HTTPException(422, "Unreadable message.")
        text = await run_in_threadpool(reply, form, look, file_report)
        return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{escape(text)}</Message></Response>', media_type="text/xml")
