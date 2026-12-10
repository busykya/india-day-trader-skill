#!/usr/bin/env python3
"""Entry Timer (India): ORB + VWAP + CPR confluence on 5-minute bars.

Calls CE (long) or PE (short) on the first COMPLETED bar after the opening
range that closes beyond the range AND on the same side of VWAP AND outside
the CPR band. Or a level you give (--level 26000 --direction up).

  python3 entry.py check NIFTY --input nifty_5m.json --now "2026-12-10 10:20"
  python3 entry.py check SENSEX --or-minutes 15 --write        # live Yahoo, if reachable
  python3 entry.py check RELIANCE --level 1340 --direction up --input rel.json

Input: INDmoney get_indian_stocks_ohlc JSON (5minute, lookback 7d), Yahoo
chart JSON or CSV. It needs yesterday's bars too (for the CPR), or --prev H,L,C.
States: pre-open, forming, waiting, triggered, expired, closed, no-data.
It never places an order.
"""
import argparse
import datetime as dt
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, "..", "common")]  # own copy first, repo's common/ second
import india_market as m  # noqa: E402


def evaluate(bars, now, sym, or_minutes=15, use_cpr=True, use_vwap=True, level=None, direction=None,
             prev=None, no_after="14:30", cfg=None):
    ex = m.exchange_of(sym)
    today = now.date()
    sess = m.session(today, ex, cfg)
    res = {"symbol": m.norm_symbol(sym), "exchange": ex, "date": str(today), "now": now.strftime("%H:%M"),
           "setup": "level" if level is not None else "orb", "or_minutes": or_minutes}
    if not sess:
        res.update(state="closed", why="market closed today (%s)" % (m.holiday_name(today, cfg) or "weekend"))
        return res
    if now < sess[0]:
        res.update(state="pre-open", why="opens %s IST" % sess[0].strftime("%H:%M"))
        return res
    days = m.by_day(bars)
    tb = days.get(today, [])
    if not tb:
        res.update(state="no-data", why="no bars for %s in the input" % today)
        return res
    mins = m.bar_minutes(tb)
    closed = [b for b in tb if b["t"] + dt.timedelta(minutes=mins) <= now]
    if prev is None:
        pd_ = m.prev_trading_day(today, ex, cfg)
        pb = days.get(pd_) or (days[max(d for d in days if d < today)] if any(d < today for d in days) else None)
        if pb:
            prev = (max(b["h"] for b in pb), min(b["l"] for b in pb), pb[-1]["c"])
    c = m.cpr(*prev) if prev else None
    rng = m.opening_range(tb, or_minutes)
    res.update(cpr=c, opening_range={"high": m.r2(rng["high"]), "low": m.r2(rng["low"]),
                                     "mid": m.r2((rng["high"] + rng["low"]) / 2)} if rng else None)
    if now < rng["end"] + dt.timedelta(minutes=mins) and level is None:
        res.update(state="forming", why="opening range forms until %s" % rng["end"].strftime("%H:%M"))
        return res
    vw = m.vwap(closed) if closed else []
    cutoff = dt.datetime.combine(today, dt.datetime.strptime(no_after, "%H:%M").time(), m.IST)
    for i, b in enumerate(closed):
        if b["t"] < rng["end"]:
            continue
        bar_end = b["t"] + dt.timedelta(minutes=mins)
        if bar_end > cutoff:
            break
        v = vw[i]
        up = (b["c"] > level) if level is not None else (b["c"] > rng["high"])
        dn = (b["c"] < level) if level is not None else (b["c"] < rng["low"])
        if level is not None and direction:
            up, dn = (up, False) if direction == "up" else (False, dn)
        if up and use_vwap and b["c"] <= v:
            up = False
        if dn and use_vwap and b["c"] >= v:
            dn = False
        if up and use_cpr and c and b["c"] <= c["tc"]:
            up = False
        if dn and use_cpr and c and b["c"] >= c["bc"]:
            dn = False
        if up or dn:
            res.update(state="triggered", side="CE" if up else "PE", direction="up" if up else "down",
                       time=bar_end.strftime("%H:%M"), price=m.r2(b["c"]), vwap=m.r2(v),
                       why="%s bar closed %s %s, %s VWAP %s%s" % (
                           b["t"].strftime("%H:%M"), m.r2(b["c"]), ("above OR high %s" % m.r2(rng["high"]) if up else
                                                                  "below OR low %s" % m.r2(rng["low"]))
                           if level is None else ("above %s" % level if up else "below %s" % level),
                           "above" if up else "below", m.r2(v),
                           (", outside CPR %s-%s" % (c["bc"], c["tc"])) if (use_cpr and c) else ""))
            return res
    last = closed[-1] if closed else tb[-1]
    if now >= cutoff:
        res.update(state="expired", why="no signal before the %s entry cut-off" % no_after, last=m.r2(last["c"]))
        return res
    v = vw[-1] if vw else None
    tgt_up = level if level is not None else rng["high"]
    tgt_dn = level if level is not None else rng["low"]
    res.update(state="waiting", last=m.r2(last["c"]), vwap=m.r2(v),
               why="last close %s; needs a close above %s%s or below %s%s" % (
                   m.r2(last["c"]), m.r2(max(tgt_up, c["tc"]) if (use_cpr and c) else tgt_up),
                   " and VWAP" if use_vwap else "",
                   m.r2(min(tgt_dn, c["bc"]) if (use_cpr and c) else tgt_dn), " and VWAP" if use_vwap else ""))
    return res


def describe(r):
    head = {"triggered": "TRIGGERED", "waiting": "WAITING", "expired": "EXPIRED", "forming": "RANGE FORMING",
            "pre-open": "NOT OPEN YET", "closed": "MARKET CLOSED", "no-data": "NO DATA"}[r["state"]]
    lines = ["%s %s  %s IST  %s" % (r["symbol"], head, r["now"], r["date"])]
    if r.get("opening_range"):
        o = r["opening_range"]
        lines.append("  opening range %s-%s (mid %s)" % (o["low"], o["high"], o["mid"]))
    if r.get("cpr"):
        c = r["cpr"]
        lines.append("  CPR %s-%s (pivot %s, width %.3f%%%s)  R1 %s  S1 %s" % (
            c["bc"], c["tc"], c["pivot"], c["width_pct"], ", narrow: trend day more likely" if c["width_pct"] < 0.1 else "",
            c["r1"], c["s1"]))
    lines.append("  " + r["why"])
    if r["state"] == "triggered":
        lines.append("  -> %s side. Next: /india-exit to set the stop, target and the option strike." % r["side"])
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("symbol")
    c.add_argument("--input", help="candles file (INDmoney/Yahoo JSON or CSV)")
    c.add_argument("--now", help='pin the IST clock, "2026-12-10 10:20"')
    c.add_argument("--or-minutes", type=int, default=15)
    c.add_argument("--level", type=float)
    c.add_argument("--direction", choices=["up", "down"])
    c.add_argument("--prev", help="yesterday H,L,C if the input has no previous day")
    c.add_argument("--no-cpr", action="store_true")
    c.add_argument("--no-vwap", action="store_true")
    c.add_argument("--config")
    c.add_argument("--write", action="store_true", help="write trader/entry.json")
    c.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    cfg = m.load_config(a.config)
    now = m.now_ist(a.now)
    bars = m.get_candles(a.symbol, a.input, "5d", "5m")
    prev = tuple(float(x) for x in a.prev.split(",")) if a.prev else None
    no_after = cfg.get("no_entries_after", "14:30")
    if m.is_expiry_day(a.symbol, now.date(), cfg):
        no_after = min(no_after, cfg.get("expiry_no_entries_after", "13:30"))
    r = evaluate(bars, now, a.symbol, a.or_minutes, not a.no_cpr, not a.no_vwap, a.level, a.direction, prev,
                 no_after, cfg)
    r["expiry_today"] = m.is_expiry_day(a.symbol, now.date(), cfg) if m.kind_of(a.symbol) == "index" else None
    if a.write:
        m.write_json(m.tpath("entry.json"), r)
    print(m.json.dumps(r, indent=2) if a.json else describe(r))
    return 0 if r["state"] == "triggered" else 1


if __name__ == "__main__":
    sys.exit(main())
