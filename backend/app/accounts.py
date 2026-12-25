"""Accounts. Citizens register themselves. Employees are invited by the admin, so nobody can claim a company.

Until the first admin account exists, every space is open: that is the demo on one's own computer.
Passwords are stored as scrypt hashes, session and invitation codes as SHA-256 fingerprints.
"""
import hashlib
import hmac
import re
import secrets
import time
from collections import defaultdict
from typing import Literal

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from . import db, places

ADMIN, CITIZEN, COOKIE = "admin", "citizen", "session"
SESSION_DAYS, INVITE_DAYS = 30, 7
TRIES, MINUTES = 10, 10  # wrong passwords from one address, or for one email, before a pause
_wrong = defaultdict(list)


def fingerprint(code):
    return hashlib.sha256(code.encode()).hexdigest()


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    return salt.hex() + ":" + hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


NOBODY = hash_password(secrets.token_hex(16))  # checked for unknown emails, so both answers take the same time


def right_password(password, stored):
    return hmac.compare_digest(hash_password(password, bytes.fromhex(stored.split(":")[0])), stored)


def is_local(request):
    """This same computer. A tunnel or proxy also looks local, so forwarded requests are refused."""
    local = request.client is not None and request.client.host in ("127.0.0.1", "::1")
    return local and not any(h in request.headers for h in ("x-forwarded-for", "forwarded", "cf-connecting-ip"))


def locked(con):
    return con.execute("SELECT 1 FROM accounts WHERE role=? AND password!=''", (ADMIN,)).fetchone() is not None


class Visitor:
    """Who sends this request: an account, or nobody."""

    def __init__(self, request: Request):
        self.account, self.code = None, request.cookies.get(COOKIE, "")
        with db.connect() as con:
            self.locked = locked(con)
            if self.code:
                self.account = con.execute(
                    "SELECT a.* FROM sessions s JOIN accounts a ON a.id=s.account WHERE s.code=? AND s.expires>?",
                    (fingerprint(self.code), time.time()),
                ).fetchone()

    def check(self, company=ADMIN):
        """company is None when a request covers every company: only the admin may do that."""
        if not self.locked or (self.account and self.account["role"] in (company or ADMIN, ADMIN)):
            return
        raise HTTPException(403 if self.account else 401, "Your account cannot open this space." if self.account else "Log in first.")


def slow_down(*keys):
    now = time.time()
    for k in keys:
        _wrong[k] = [t for t in _wrong[k] if now - t < MINUTES * 60]
        if len(_wrong[k]) >= TRIES:
            raise HTTPException(429, f"Too many tries. Wait {MINUTES} minutes.")


def open_session(con, response, request, account_id):
    code = secrets.token_urlsafe(32)
    con.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
    con.execute("INSERT INTO sessions (code, account, expires) VALUES (?,?,?)", (fingerprint(code), account_id, time.time() + SESSION_DAYS * 86400))
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(COOKIE, code, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=secure)


def public(a):
    return a and {"id": a["id"], "name": a["name"], "email": a["email"], "role": a["role"]}


def bring_points(con, phone, account):
    """What this phone did before logging in now belongs to the account, so a lost phone loses nothing."""
    if phone and phone != account["wallet"]:
        for table in ("points", "reports", "tickets"):
            con.execute(f"UPDATE {table} SET wallet=? WHERE wallet=?", (account["wallet"], phone))


class Email(BaseModel):
    email: str = Field(max_length=200)

    @field_validator("email")
    @classmethod
    def tidy(cls, v):
        v = v.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
            raise ValueError("Write a full email address.")
        return v


class Login(Email):
    password: str = Field(max_length=200)


class Register(Login):
    name: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=8, max_length=200)
    admin: bool = False  # only the first one, and only on the server's own computer


class Invite(Email):
    name: str = Field(min_length=1, max_length=40)
    role: Literal["admin", "city", "tram", "bus"]


class Accept(BaseModel):
    code: str = Field(max_length=100)
    password: str = Field(min_length=8, max_length=200)


def add(con, email, name, role, password="", invite=""):
    if con.execute("SELECT 1 FROM accounts WHERE email=?", (email,)).fetchone():
        raise HTTPException(409, "This email already has an account.")
    return con.execute(
        "INSERT INTO accounts (email, name, role, password, wallet, invite, created) VALUES (?,?,?,?,?,?,?)",
        (email, name.strip(), role, password, secrets.token_hex(32), invite, time.time()),
    ).lastrowid


def get(con, account_id):
    a = con.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
    if not a:
        raise HTTPException(404, "This account does not exist.")
    return a


def routes(app, phone_wallet):
    """phone_wallet: the dependency that reads the wallet of the phone itself."""

    @app.get("/api/me")
    def me(v: Visitor = Depends()):
        return {"account": public(v.account), "locked": v.locked}

    @app.post("/api/register")
    def register(r: Register, request: Request, response: Response, phone: str = Depends(phone_wallet)):
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            if r.admin and (locked(con) or not is_local(request)):
                raise HTTPException(403, "The first admin account is created once, on the server's own computer.")
            a = get(con, add(con, r.email, r.name, ADMIN if r.admin else CITIZEN, hash_password(r.password)))
            bring_points(con, phone, a)
            open_session(con, response, request, a["id"])
        return public(a)

    @app.post("/api/login")
    def login(r: Login, request: Request, response: Response, phone: str = Depends(phone_wallet)):
        keys = (request.client.host if request.client else "", r.email)
        slow_down(*keys)
        with db.connect() as con:
            a = con.execute("SELECT * FROM accounts WHERE email=? AND password!=''", (r.email,)).fetchone()
            if not right_password(r.password, a["password"] if a else NOBODY) or not a:
                for k in keys:
                    _wrong[k].append(time.time())
                raise HTTPException(401, "Wrong email or password.")
            bring_points(con, phone, a)
            open_session(con, response, request, a["id"])
        return public(a)

    @app.post("/api/logout")
    def logout(response: Response, v: Visitor = Depends()):
        with db.connect() as con:
            con.execute("DELETE FROM sessions WHERE code=?", (fingerprint(v.code),))
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.post("/api/me/delete")
    def forget_me(r: Login, response: Response, v: Visitor = Depends()):
        """The right to be forgotten. Reports stay on the map, without any link to the person."""
        if not v.account or v.account["email"] != r.email or not right_password(r.password, v.account["password"]):
            raise HTTPException(401, "Wrong email or password.")
        with db.connect() as con:
            if v.account["role"] == ADMIN and con.execute("SELECT COUNT(*) n FROM accounts WHERE role=? AND password!=''", (ADMIN,)).fetchone()["n"] == 1:
                raise HTTPException(409, "This is the only admin. Invite another admin first.")
            remove(con, v.account)
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.get("/api/team")
    def team(v: Visitor = Depends()):
        v.check()
        with db.connect() as con:
            rows = con.execute("SELECT * FROM accounts WHERE role!=? ORDER BY role, name", (CITIZEN,)).fetchall()
            citizens = con.execute("SELECT COUNT(*) n FROM accounts WHERE role=?", (CITIZEN,)).fetchone()["n"]
        names = {k: c["name"] for k, c in places.COMPANIES.items()} | {ADMIN: "Admin"}
        return {"people": [{**public(a), "space": names[a["role"]], "waiting": not a["password"]} for a in rows], "citizens": citizens, "locked": v.locked}

    @app.post("/api/team")
    def invite(r: Invite, v: Visitor = Depends()):
        v.check()
        if not v.locked:
            raise HTTPException(409, "Create your own admin account first.")
        code = secrets.token_urlsafe(24)
        with db.connect() as con:
            old = con.execute("SELECT * FROM accounts WHERE email=? AND password=''", (r.email,)).fetchone()
            if old:  # a new link for somebody who never used the first one
                con.execute("DELETE FROM accounts WHERE id=?", (old["id"],))
            add(con, r.email, r.name, r.role, invite=fingerprint(code))
        return {"path": f"/#/invite?code={code}", "days": INVITE_DAYS}

    @app.post("/api/team/{account_id}/remove")
    def remove_person(account_id: int, v: Visitor = Depends()):
        v.check()
        if v.account and v.account["id"] == account_id:
            raise HTTPException(409, "You cannot remove yourself here.")
        with db.connect() as con:
            a = get(con, account_id)
            if a["role"] == CITIZEN:
                raise HTTPException(409, "This is a citizen's account.")
            remove(con, a)
        return {"ok": True}

    @app.post("/api/invite")
    def accept(r: Accept, request: Request, response: Response):
        with db.connect() as con:
            a = con.execute("SELECT * FROM accounts WHERE invite=? AND password='' AND created>?", (fingerprint(r.code), time.time() - INVITE_DAYS * 86400)).fetchone()
            if not a:
                raise HTTPException(404, "This invitation was already used or is too old. Ask for a new one.")
            con.execute("UPDATE accounts SET password=?, invite='' WHERE id=?", (hash_password(r.password), a["id"]))
            open_session(con, response, request, a["id"])
        return public(a)


def remove(con, a):
    con.execute("DELETE FROM sessions WHERE account=?", (a["id"],))
    con.execute("DELETE FROM points WHERE wallet=?", (a["wallet"],))
    con.execute("DELETE FROM tickets WHERE wallet=?", (a["wallet"],))
    con.execute("UPDATE reports SET wallet='', reporter='' WHERE wallet=?", (a["wallet"],))
    con.execute("DELETE FROM accounts WHERE id=?", (a["id"],))
