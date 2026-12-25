"""Points and free rides. Points count only once the place is really clean.

A wallet is a secret kept by the citizen's phone. The server stores only its fingerprint, so typing
somebody else's nickname gives nothing. Losing the phone means losing the points.
"""
import hashlib
import secrets
import time

from fastapi import HTTPException

from . import db, places

REPORT, CONFIRM = 30, 2
DAILY_REPORTS = 5  # rewarded reports per wallet and per day
# Our examples, to be agreed with each company.
TICKET_POINTS = 90
MONTHLY_TICKETS = 100  # per company, so its cost is known in advance
RIDES = ("tram", "bus")
MONTH = 30 * 86400


def fingerprint(wallet):
    return hashlib.sha256(wallet.encode()).hexdigest() if wallet else ""


def promise(con, wallet, reporter, points, why, report_id, place_id):
    """Points wait until the place is clean. Nothing for too many reports, or twice a day for the same stop."""
    if wallet:
        since = time.time() - 86400
        today = con.execute(
            """SELECT p.report_id, r.place FROM points p JOIN reports r ON r.id=p.report_id
               WHERE p.wallet=? AND p.created>? AND p.points>0""", (wallet, since),
        ).fetchall()
        if len(today) >= DAILY_REPORTS or any(t["report_id"] == report_id or (place_id and t["place"] == place_id) for t in today):
            return False
    db.award(con, wallet, reporter, points, why, report_id, pending=True)
    return bool(wallet or reporter)


def confirm(con, report_id):
    """The place is clean: waiting points become real."""
    con.execute("UPDATE points SET pending=0 WHERE report_id=?", (report_id,))


def cancel(con, report_id):
    con.execute("DELETE FROM points WHERE report_id=? AND pending=1", (report_id,))


def _sum(con, wallet, pending):
    return con.execute("SELECT COALESCE(SUM(points),0) n FROM points WHERE wallet=? AND pending=?", (wallet, pending)).fetchone()["n"]


def balance(con, wallet):
    tickets = con.execute("SELECT code, company, created, used FROM tickets WHERE wallet=? ORDER BY created DESC", (wallet,)).fetchall()
    return {
        "points": _sum(con, wallet, 0), "waiting": _sum(con, wallet, 1), "price": TICKET_POINTS,
        "rides": [{"id": c, "name": places.COMPANIES[c]["name"]} for c in RIDES],
        "tickets": [{**dict(t), "company_name": places.COMPANIES[t["company"]]["name"]} for t in tickets],
    }


def given(con, company):
    """Tickets of the last 30 days."""
    r = con.execute("SELECT COUNT(*) n, COUNT(used) used FROM tickets WHERE company=? AND created>?", (company, time.time() - MONTH)).fetchone()
    return {"given": r["n"], "used": r["used"], "limit": MONTHLY_TICKETS}


def buy(con, wallet, company):
    con.execute("BEGIN IMMEDIATE")  # two taps at the same moment must not spend the same points
    if _sum(con, wallet, 0) < TICKET_POINTS:
        raise HTTPException(409, "Not enough points yet.")
    if given(con, company)["given"] >= MONTHLY_TICKETS:
        raise HTTPException(409, "No more free rides from this company this month. Your points are kept.")
    code = secrets.token_urlsafe(16)
    con.execute("INSERT INTO tickets (code, wallet, company, created) VALUES (?,?,?,?)", (code, wallet, company, time.time()))
    db.award(con, wallet, "", -TICKET_POINTS, "free ride", None)
    return code


def look(con, code):
    t = con.execute("SELECT company, used FROM tickets WHERE code=?", (code,)).fetchone()
    if not t:
        raise HTTPException(404, "This ticket does not exist.")
    return {"company": t["company"], "company_name": places.COMPANIES[t["company"]]["name"], "used": t["used"]}


def use(con, code):
    look(con, code)
    done = con.execute("UPDATE tickets SET used=? WHERE code=? AND used IS NULL", (time.time(), code)).rowcount
    if not done:
        raise HTTPException(409, "This ticket was already used.")
    return look(con, code)
