#!/usr/bin/env python3
"""Risk Manager (India): PASS or BLOCK every proposed order before it can
reach a broker, and record the verdict so /india-broker only shows orders
that passed today.

  python3 check.py                 # trader/orders.json
  python3 check.py --now "2026-12-10 10:05" --json

Entries (BUY to open) are checked against: stop + target present, option
BUY only (no naked option selling unless allowed), loss at the stop incl.
charges <= max loss per trade, today's realised loss + open risk <= daily loss
limit, trades per day, stop after N losses in a row, the entry window (tighter
on an index expiry day), market open, holiday, lot multiple, freeze quantity,
minimum premium, bid-ask spread, outlay and cash, reward:risk, blocked
symbols, the F&O ban list, event days (RBI policy, Budget, results), and
duplicates. Exits (SELL that closes what you hold) are never blocked by a day
limit.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, "..", "common")]  # own copy first, repo's common/ second
import india_market as m  # noqa: E402

RULES = {"max_loss_per_trade": 1500, "max_daily_loss": 3000, "max_trades_per_day": 3,
         "stop_after_losses": 2, "min_reward_risk": 1.0, "no_entries_before": "09:30",
         "no_entries_after": "14:30", "expiry_no_entries_after": "13:30",
         "no_entries_before_mcx": "09:15", "no_entries_after_mcx": "23:00",
         "min_premium": 5.0, "max_spread_pct": 3.0, "max_premium_outlay_pct": 50, "capital": 100000,
         "allow_option_selling": False, "require_stop": True, "blocked": [], "events": [],
         "freeze_qty": {"NIFTY": 1800, "BANKNIFTY": 900, "SENSEX": 1000}}


def fingerprint(o):
    keys = ("symbol", "strike", "option_type", "expiry", "side", "quantity", "limit_price", "stop_loss", "target",
            "date")
    return hashlib.sha256(json.dumps({k: o.get(k) for k in keys}, sort_keys=True).encode()).hexdigest()[:16]


def day_stats(log, today):
    trades = [e for e in log if e.get("date") == today and e.get("event") == "placed" and e.get("side") == "BUY"]
    closed = [e for e in log if e.get("date") == today and e.get("event") == "closed"]
    realised = sum(e.get("pnl", 0) for e in closed)
    streak = 0
    for e in reversed(closed):
        if e.get("pnl", 0) < 0:
            streak += 1
        else:
            break
    open_risk = sum(e.get("max_loss", 0) for e in trades if not e.get("closed"))
    return {"trades": len(trades), "realised": realised, "loss_streak": streak, "open_risk": open_risk}


def check(o, cfg, now, stats, held=None, cash=None, ban=None, placed=None):
    r = dict(RULES)
    r.update(cfg)
    fails, notes = [], []
    sym = o.get("symbol")
    today = now.date()
    ex = o.get("exchange", m.exchange_of(sym or ""))
    side = o.get("side")
    closing = side == "SELL" and held is not None and held >= o.get("quantity", 0) > 0
    if o.get("date") and o["date"] != str(today):
        fails.append("order is for %s, not today" % o["date"])
    if not m.is_trading_day(today, ex, cfg):
        fails.append("%s is closed today (%s)" % (ex, m.holiday_name(today, cfg) or "weekend"))
    st = m.market_status(now, ex, cfg)
    if not st["open"] and not closing:
        fails.append("market not open now (%s)" % st["phase"])
    lot = o.get("lot_size") or m.lot_size(sym, cfg)
    if lot and o.get("quantity", 0) % lot:
        fails.append("quantity %s is not a multiple of the lot %s" % (o.get("quantity"), lot))
    fq = r["freeze_qty"].get(sym)
    if fq and o.get("quantity", 0) > fq:
        fails.append("quantity above the freeze limit %d: split the order" % fq)
    if closing:
        notes.append("closing %d you hold: day limits do not apply" % o["quantity"])
        return fails, notes
    if side == "SELL" and o.get("instrument") == "OPTION" and not r["allow_option_selling"]:
        fails.append("option SELLING (writing) is off: unlimited risk. Set allow_option_selling only if you mean it")
    if r["require_stop"] and not (o.get("stop_loss") and o.get("target")):
        fails.append("no stop-loss or target on the order")
    if sym in r["blocked"]:
        fails.append("%s is on your blocked list" % sym)
    if ban and sym in ban:
        fails.append("%s is in the F&O ban period today (no new positions)" % sym)
    for ev in r["events"]:
        if ev.get("date") == str(today) and (not ev.get("symbols") or sym in ev["symbols"]):
            (fails if ev.get("block") else notes).append("event today: %s" % ev.get("name"))
    hm = now.strftime("%H:%M")
    before = r["no_entries_before_mcx"] if ex == "MCX" else r["no_entries_before"]
    after = r["no_entries_after_mcx"] if ex == "MCX" else r["no_entries_after"]
    if m.kind_of(sym) == "index" and m.is_expiry_day(sym, today, cfg):
        after = min(after, r["expiry_no_entries_after"])
        notes.append("%s expiry day: entries close at %s" % (sym, after))
    if hm < before or hm > after:
        fails.append("outside the entry window %s-%s (now %s)" % (before, after, hm))
    lp, sl, tg = o.get("limit_price") or 0, o.get("stop_loss") or 0, o.get("target") or 0
    if lp < r["min_premium"]:
        fails.append("premium %s below the minimum %s: lottery ticket" % (lp, r["min_premium"]))
    ml = o.get("max_loss") or (lp - sl) * o.get("quantity", 0)
    if ml > r["max_loss_per_trade"]:
        fails.append("loss at the stop %s > max loss per trade %s" % (m.inr(ml), m.inr(r["max_loss_per_trade"])))
    if stats["realised"] < 0 and -stats["realised"] + stats["open_risk"] + ml > r["max_daily_loss"]:
        fails.append("daily loss limit: lost %s today, this trade risks %s more, limit %s" % (
            m.inr(-stats["realised"]), m.inr(ml), m.inr(r["max_daily_loss"])))
    elif stats["open_risk"] + ml > r["max_daily_loss"]:
        fails.append("open risk %s + this %s > daily loss limit %s" % (
            m.inr(stats["open_risk"]), m.inr(ml), m.inr(r["max_daily_loss"])))
    if stats["trades"] >= r["max_trades_per_day"]:
        fails.append("already %d trades today (limit %d)" % (stats["trades"], r["max_trades_per_day"]))
    if stats["loss_streak"] >= r["stop_after_losses"]:
        fails.append("%d losses in a row today: done for the day" % stats["loss_streak"])
    if lp > sl > 0 and tg > lp:
        rr = (tg - lp) / (lp - sl)
        if rr < r["min_reward_risk"]:
            fails.append("reward:risk %.2f below your minimum %s" % (rr, r["min_reward_risk"]))
    elif side == "BUY":
        fails.append("stop must be below and target above the limit price")
    outlay = lp * o.get("quantity", 0)
    if outlay > r["capital"] * r["max_premium_outlay_pct"] / 100:
        fails.append("premium outlay %s above %s%% of capital" % (m.inr(outlay), r["max_premium_outlay_pct"]))
    if cash is not None and outlay > cash:
        fails.append("outlay %s above available funds %s" % (m.inr(outlay), m.inr(cash)))
    bid, ask = o.get("bid"), o.get("ask")
    if bid and ask and lp and (ask - bid) / lp * 100 > r["max_spread_pct"]:
        fails.append("spread %.1f%% of premium is too wide" % ((ask - bid) / lp * 100))
    if placed and fingerprint(o) in placed:
        fails.append("this exact order was already placed today")
    return fails, notes


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--orders")
    a.add_argument("--config")
    a.add_argument("--cash", type=float)
    a.add_argument("--now")
    a.add_argument("--json", action="store_true")
    args = a.parse_args(argv)
    cfg = m.load_config(args.config)
    now = m.now_ist(args.now)
    today = str(now.date())
    doc = m.read_json(args.orders or m.tpath("orders.json"))
    if not doc or not doc.get("orders"):
        raise SystemExit("no orders: run /india-budget first")
    log = (m.read_json(m.tpath("state", "broker.json"), {}) or {}).get("log", [])
    stats = day_stats(log, today)
    port = m.read_json(m.tpath("portfolio.json"), {}) or {}
    cash = args.cash if args.cash is not None else port.get("cash")
    ban = set((m.read_json(m.tpath("fo_ban.json"), {}) or {}).get(today, []))
    placed = {e.get("fingerprint") for e in log if e.get("date") == today and e.get("event") == "placed"}
    state = m.read_json(m.tpath("state", "risk.json"), {}) or {}
    out = []
    for i, o in enumerate(doc["orders"], 1):
        held = (port.get("positions", {}) or {}).get(o.get("slug") or "", 0)
        fails, notes = check(o, cfg, now, stats, held if o.get("side") == "SELL" else None, cash, ban, placed)
        fp = fingerprint(o)
        v = "BLOCK" if fails else "PASS"
        state[fp] = {"verdict": v, "date": today, "at": now.strftime("%H:%M"), "reasons": fails}
        out.append({"index": i, "verdict": v, "fingerprint": fp, "reasons": fails, "notes": notes})
        if not args.json:
            print("ORDER %d %s: %s %s %s %s x%s @ %s" % (i, v, o.get("side"), o.get("symbol"), (int(o["strike"]) if isinstance(o.get("strike"), float) and o["strike"].is_integer() else o.get("strike", "")),
                                                      o.get("option_type", ""), o.get("quantity"), o.get("limit_price")))
            for f in fails:
                print("  BLOCK: " + f)
            for n in notes:
                print("  note: " + n)
    m.write_json(m.tpath("state", "risk.json"), state)
    if args.json:
        print(json.dumps(out, indent=2))
    elif all(x["verdict"] == "PASS" for x in out):
        print("  Next: /india-broker shows the ticket and asks for your yes.")
    return 0 if all(x["verdict"] == "PASS" for x in out) else 3


if __name__ == "__main__":
    sys.exit(main())
