import json
import sqlite3
import time
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
  id INTEGER PRIMARY KEY, created REAL NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL,
  status TEXT NOT NULL, hazard INTEGER NOT NULL, note TEXT NOT NULL, reporter TEXT NOT NULL,
  photo TEXT, detections TEXT NOT NULL, amount REAL NOT NULL, merged INTEGER NOT NULL DEFAULT 1,
  simulated INTEGER NOT NULL DEFAULT 0, after_photo TEXT, after_detections TEXT,
  verification TEXT, closed REAL
);
CREATE TABLE IF NOT EXISTS cameras (
  place TEXT PRIMARY KEY, seen REAL NOT NULL, state TEXT NOT NULL, check_ms INTEGER,
  report_id INTEGER, before_photo TEXT, before_detections TEXT
);
CREATE TABLE IF NOT EXISTS tickets (
  code TEXT PRIMARY KEY, wallet TEXT NOT NULL, company TEXT NOT NULL, created REAL NOT NULL, used REAL
);
CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, role TEXT NOT NULL,
  password TEXT NOT NULL, wallet TEXT NOT NULL, invite TEXT NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (code TEXT PRIMARY KEY, account INTEGER NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS trucks (
  id INTEGER PRIMARY KEY, company TEXT NOT NULL, name TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL,
  seen REAL NOT NULL, mock INTEGER NOT NULL, key TEXT NOT NULL, load REAL NOT NULL DEFAULT 0,
  task TEXT NOT NULL DEFAULT '', report_id INTEGER, sent REAL, why TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS whatsapp (wallet TEXT PRIMARY KEY, draft TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS whatsapp_answers (id TEXT PRIMARY KEY, text TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS points (id INTEGER PRIMARY KEY, reporter TEXT, points INTEGER, why TEXT, created REAL);
"""

# Added after the first version: older databases get these columns, and keep their reports.
NEW_COLUMNS = {
    "reports": {
        "company": "TEXT NOT NULL DEFAULT 'city'", "place": "TEXT", "source": "TEXT NOT NULL DEFAULT 'citizen'",
        "wallet": "TEXT NOT NULL DEFAULT ''",
    },
    "points": {"wallet": "TEXT NOT NULL DEFAULT ''", "report_id": "INTEGER", "pending": "INTEGER NOT NULL DEFAULT 0"},
}


def migrate(con):
    for table, columns in NEW_COLUMNS.items():
        have = {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
        for name, kind in columns.items():
            if name not in have:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")


@contextmanager
def connect():
    config.PHOTOS.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(SCHEMA)
        migrate(con)
        with con:
            yield con
    finally:
        con.close()


def insert(con, **f):
    f.setdefault("created", time.time())
    f["detections"] = json.dumps(f.get("detections", []))
    cols = ",".join(f)
    return con.execute(f"INSERT INTO reports ({cols}) VALUES ({','.join('?' * len(f))})", list(f.values())).lastrowid


def award(con, wallet, reporter, points, why, report_id, pending=False):
    if wallet or reporter:
        con.execute(
            "INSERT INTO points (wallet, reporter, points, why, created, report_id, pending) VALUES (?,?,?,?,?,?,?)",
            (wallet, reporter, points, why, time.time(), report_id, int(pending)),
        )
