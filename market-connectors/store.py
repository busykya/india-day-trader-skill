"""SQLite snapshot store, so the tracker works without Excel (and runs on any OS)."""
from __future__ import annotations

import sqlite3

from connectors.base import ChainSnapshot, Leg, StrikeRow

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshot(id INTEGER PRIMARY KEY, ts TEXT, source TEXT, symbol TEXT, expiry TEXT, spot REAL);
CREATE TABLE IF NOT EXISTS leg(snapshot_id INTEGER, strike REAL, side TEXT, ltp REAL, oi REAL, oi_change REAL,
  volume REAL, iv REAL, bid REAL, ask REAL, delta REAL);
CREATE INDEX IF NOT EXISTS leg_snap ON leg(snapshot_id);
"""
F = ("ltp", "oi", "oi_change", "volume", "iv", "bid", "ask", "delta")


def connect(path: str = "trader/state/snapshots.db") -> sqlite3.Connection:
    import os
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


def save(db, s: ChainSnapshot) -> int:
    cur = db.execute("INSERT INTO snapshot(ts,source,symbol,expiry,spot) VALUES(?,?,?,?,?)",
                     (s.ts, s.source, s.symbol, s.expiry, s.spot))
    sid = cur.lastrowid
    for r in s.rows:
        for side, leg in (("C", r.call), ("P", r.put)):
            db.execute("INSERT INTO leg VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (sid, r.strike, side, *[getattr(leg, f) for f in F]))
    db.commit()
    return sid


def latest(db, symbol: str, expiry: str | None = None, skip: int = 0) -> ChainSnapshot | None:
    q = "SELECT id,ts,source,symbol,expiry,spot FROM snapshot WHERE symbol=?" + (" AND expiry=?" if expiry else "")
    q += " ORDER BY id DESC LIMIT 1 OFFSET ?"
    row = db.execute(q, (symbol, *( [expiry] if expiry else []), skip)).fetchone()
    if not row:
        return None
    sid, ts, source, sym, exp, spot = row
    rows: dict[float, StrikeRow] = {}
    for strike, side, *vals in db.execute(f"SELECT strike,side,{','.join(F)} FROM leg WHERE snapshot_id=?", (sid,)):
        r = rows.setdefault(strike, StrikeRow(strike=strike))
        setattr(r, "call" if side == "C" else "put", Leg(**dict(zip(F, vals))))
    return ChainSnapshot(symbol=sym, expiry=exp, spot=spot, source=source, ts=ts, rows=list(rows.values()))
