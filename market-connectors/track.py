"""Tracker: fetch a chain every N seconds, store it, print a one-line read, write latest.json.

  python track.py NIFTY --every 180                 # market hours loop (fallback order dhan > angelone > nse)
  python track.py NIFTY --once --provider nse
  python track.py --from-json chain.json NIFTY      # analyse a chain saved from Claude's INDmoney connector

Read-only. No order code exists in this package.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from dataclasses import asdict
from datetime import datetime

import analytics
import connectors
import store
from connectors.base import IST, ChainSnapshot
from connectors.indmoney_json import from_indmoney


def fill_oi_change(snap: ChainSnapshot, prev: ChainSnapshot | None) -> None:
    """Providers without OI change (Angel): use change since the previous stored snapshot."""
    if not prev or prev.expiry != snap.expiry:
        return
    p = {r.strike: r for r in prev.rows}
    for r in snap.rows:
        q = p.get(r.strike)
        for side in ("call", "put"):
            leg = getattr(r, side)
            if leg.oi_change is None and q is not None and leg.oi is not None and getattr(q, side).oi is not None:
                leg.oi_change = leg.oi - getattr(q, side).oi


def market_open() -> bool:
    n = datetime.now(IST)
    return n.weekday() < 5 and (9, 0) <= (n.hour, n.minute) <= (15, 30)


def once(symbol, expiry, order, db) -> dict:
    snap = connectors.fetch_chain(symbol, expiry, order)
    fill_oi_change(snap, store.latest(db, symbol, snap.expiry))
    store.save(db, snap)
    out = analytics.summary(snap)
    os.makedirs("trader", exist_ok=True)
    with open("trader/chain_latest.json", "w") as f:
        json.dump({"summary": out, "rows": [asdict(r) for r in snap.sorted_rows()]}, f, indent=1)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("symbol", nargs="?", default="NIFTY")
    ap.add_argument("--expiry")
    ap.add_argument("--provider", help="comma list, e.g. dhan,nse (default dhan,angelone,nse)")
    ap.add_argument("--every", type=int, default=180)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--db", default="trader/state/snapshots.db")
    ap.add_argument("--from-json")
    a = ap.parse_args()

    if a.from_json:
        snap = from_indmoney(json.load(open(a.from_json)), a.symbol.upper())
        print(json.dumps(analytics.summary(snap), indent=1))
        return
    order = tuple(a.provider.split(",")) if a.provider else ("dhan", "angelone", "nse")
    db = store.connect(a.db)
    while True:
        if a.once or market_open():
            try:
                s = once(a.symbol.upper(), a.expiry, order, db)
                print(f"{s['ts']} {s['source']} spot={s['spot']} pcr={s['pcr']} maxpain={s['max_pain']} "
                      f"callwall={s['call_walls'][0]} putwall={s['put_walls'][0]}")
            except Exception as e:  # noqa: BLE001  (keep the loop alive; log and retry next tick)
                print(f"{datetime.now(IST):%H:%M:%S} fetch failed: {e}")
        if a.once:
            break
        time.sleep(a.every)


if __name__ == "__main__":
    main()
