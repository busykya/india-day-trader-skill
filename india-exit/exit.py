#!/usr/bin/env python3
"""Exit Planner (India): the stop, the target, the strike and the time exit,
set BEFORE the entry. Works on the underlying (index/stock/MCX future) and
translates the levels into option premium with the chain's delta and gamma.

  python3 exit.py plan --chain nifty_chain.json --write          # from trader/entry.json
  python3 exit.py plan --symbol NIFTY --side CE --entry 26010 --stop or-mid --target 1.5R --chain c.json
  python3 exit.py plan --symbol CRUDEOIL --side PE --entry 7580 --stop 7640 --target 7480 --chain crude.json

--stop   or-mid (default) | or-opposite | cpr | atr:0.5 | pct:0.3 | <price>
--target 1.5R (default) | 1R | 2R | <price> | r1 | s1 | cpr-r2 ...
--strike ATM (default) | ITM1 | OTM1 ; on an index expiry day ATM is replaced by
         ITM1 unless --strike is given, to cut the theta bleed.
Volatility check (from the chain's premiums, Black-76): the strike's IV, the
1-sigma move priced for the rest of today, how many sigmas the target asks for,
and theta per day as a share of the premium. Chains without greeks (MCX) get
delta/gamma computed from the solved IV instead of assumed.
Writes trader/plan.json for the Time Machine, Budget, Risk and Alerts.
"""
import argparse
import datetime as dt
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, "..", "common")]  # own copy first, repo's common/ second
import india_market as m  # noqa: E402


def stop_level(rule, side, entry, ent, daily_atr):
    up = side == "CE"
    o = (ent or {}).get("opening_range") or {}
    c = (ent or {}).get("cpr") or {}
    r = str(rule).lower()
    if r == "or-mid" and o:
        return o["mid"], "opening-range midpoint"
    if r == "or-opposite" and o:
        return (o["low"] if up else o["high"]), "opposite end of the opening range"
    if r == "cpr" and c:
        return (c["bc"] if up else c["tc"]), "far side of the CPR"
    if r.startswith("atr:") and daily_atr:
        k = float(r.split(":")[1])
        return (entry - k * daily_atr if up else entry + k * daily_atr), "%.2f x daily ATR (%.1f)" % (k, daily_atr)
    if r.startswith("pct:"):
        k = float(r.split(":")[1]) / 100
        return (entry * (1 - k) if up else entry * (1 + k)), "%s%% from entry" % r.split(":")[1]
    try:
        return float(rule), "your price"
    except ValueError:
        raise SystemExit("stop rule %r needs data that is missing (entry.json or --atr)" % rule)


def target_level(rule, side, entry, stop, ent):
    up = side == "CE"
    r = str(rule).lower()
    if r.endswith("r"):
        k = float(r[:-1])
        risk = abs(entry - stop)
        return (entry + k * risk if up else entry - k * risk), "%sR" % r[:-1]
    c = (ent or {}).get("cpr") or {}
    if r in c:
        return c[r], "CPR " + r.upper()
    return float(rule), "your price"


def plan(sym, side, entry, stop_rule="or-mid", target_rule="1.5R", chain=None, ent=None, strike_mode=None,
         daily_atr=None, now=None, cfg=None):
    cfg = cfg or {}
    sym = m.norm_symbol(sym)
    side = side.upper()
    now = now or m.now_ist()
    stop, stop_why = stop_level(stop_rule, side, entry, ent, daily_atr)
    up = side == "CE"
    problems = []
    if (up and stop >= entry) or (not up and stop <= entry):
        problems.append("stop %.2f is on the wrong side of the entry %.2f" % (stop, entry))
    target, tgt_why = target_level(target_rule, side, entry, stop, ent)
    if (up and target <= entry) or (not up and target >= entry):
        problems.append("target %.2f is on the wrong side of the entry" % target)
    risk_pts = abs(entry - stop)
    if risk_pts < entry * 0.0005:
        problems.append("stop only %.2f points away: inside normal noise" % risk_pts)
    ex = m.exchange_of(sym)
    expiry_day = m.kind_of(sym) == "index" and m.is_expiry_day(sym, now.date(), cfg)
    flat_by = cfg.get("flat_by_mcx", "23:15") if ex == "MCX" else cfg.get("flat_by", "15:15")
    if expiry_day:
        flat_by = min(flat_by, cfg.get("expiry_flat_by", "15:00"))
    doc = {"symbol": sym, "exchange": ex, "date": str(now.date()), "side": side,
           "direction": "up" if up else "down", "setup": (ent or {}).get("setup", "manual"),
           "underlying": {"entry": m.r2(entry), "stop": m.r2(stop), "target": m.r2(target),
                          "risk_points": m.r2(risk_pts), "reward_points": m.r2(abs(target - entry)),
                          "rr": m.r2(abs(target - entry) / risk_pts) if risk_pts else None,
                          "stop_rule": stop_why, "target_rule": tgt_why},
           "flat_by": flat_by, "expiry_day": expiry_day, "problems": problems, "option": None}
    if chain:
        mode = strike_mode or ("ITM1" if expiry_day else "ATM")
        leg = m.pick_strike(chain, side, mode, spot=entry)
        ltp = leg.get("ltp") or 0
        delta = leg.get("delta")
        gamma = leg.get("gamma") or 0
        vol = vol_check(chain, leg, side, entry, target, now, cfg, ex)
        if delta is None and vol.get("delta") is not None:   # MCX chains: compute from the solved IV
            delta, gamma = vol["delta"], vol["gamma"]
            greeks = "computed from premium (Black-76, IV %.1f%%)" % vol["iv"]
        elif delta is None:        # no greeks and no IV: assume by moneyness
            delta = 0.5 if mode == "ATM" else (0.62 if mode.startswith("ITM") else 0.38)
            delta = delta if up else -delta
            gamma = 0
            greeks = "assumed (chain has no greeks)"
        else:
            greeks = "from chain"
        p_stop = max(0.05, ltp + m.premium_move(delta, gamma, stop - entry))
        p_tgt = max(0.05, ltp + m.premium_move(delta, gamma, target - entry))
        cap = cfg.get("max_premium_stop_pct", 40)
        if ltp and (ltp - p_stop) / ltp * 100 > cap:
            problems.append("premium stop is %.0f%% below entry premium (cap %s%%): tighten the stop or pick ITM"
                            % ((ltp - p_stop) / ltp * 100, cap))
        if leg.get("bid") and leg.get("ask") and ltp:
            spr = (leg["ask"] - leg["bid"]) / ltp * 100
            if spr > cfg.get("max_spread_pct", 3):
                problems.append("bid-ask spread %.1f%% of premium: illiquid strike" % spr)
        lot = m.lot_size(sym, cfg, chain)
        doc["option"] = {"strike": leg["strike"], "type": side, "expiry": chain.get("expiry"), "mode": mode,
                         "premium": m.r2(ltp), "stop": m.tick_round(p_stop, 0.05, down=True),
                         "target": m.tick_round(p_tgt), "delta": delta, "gamma": gamma, "greeks": greeks,
                         "lot": lot, "slug": leg.get("slug"), "id": leg.get("id"),
                         "bid": leg.get("bid"), "ask": leg.get("ask"),
                         "risk_per_lot": m.r2((ltp - p_stop) * lot) if lot else None,
                         "reward_per_lot": m.r2((p_tgt - ltp) * lot) if lot else None,
                         "vol": {k: vol[k] for k in vol if k not in ("delta", "gamma")}}
        doc["checks"] = vol.get("checks", [])
    return doc


def vol_check(chain, leg, side, entry, target, now, cfg, exchange):
    """IV of the chosen strike, the priced move for the rest of today, sigmas the target needs,
    theta per day vs premium. Warnings only: they inform, they do not block the plan."""
    out = {"checks": []}
    try:
        v = m.chain_vol(chain, now, cfg, exchange)
    except Exception as e:  # never let the check break the plan
        out["checks"].append("volatility check skipped: %s" % e)
        return out
    row = next((r for r in v["rows"] if r["strike"] == leg["strike"]), None)
    lg = (row or {}).get(side.lower(), {})
    out.update(iv=lg.get("iv"), atm_iv=v["atm_iv"], delta=lg.get("delta"), gamma=lg.get("gamma"),
               theta_day=lg.get("theta"), move_rest_of_day=v["move_rest_of_day"], move_one_day=v["move_one_day"],
               days_left=v["days_left"])
    if not lg.get("iv"):
        out["checks"].append("no IV for this strike (premium missing or below intrinsic)")
        return out
    dist = abs(target - entry)
    sig = v["move_rest_of_day"] or v["move_one_day"]
    if sig:
        out["target_sigma"] = round(dist / sig, 2)
        out["touch_odds_pct"] = round(2 * (1 - m._ncdf(dist / sig)) * 100, 1)   # reflection principle
        if out["target_sigma"] > 1.0:
            out["checks"].append("target needs %.1f sigma of the %s move priced in (+/-%.0f pts): the option "
                                 "market gives about %.0f%% odds of price even touching it; consider a nearer target"
                                 % (out["target_sigma"], "rest-of-today" if v["move_rest_of_day"] else "one-day", sig,
                                    out["touch_odds_pct"]))
    prem = leg.get("ltp") or 0
    th = leg.get("theta") if leg.get("theta") is not None else lg.get("theta")
    if prem and th:
        out["theta_pct_day"] = round(abs(th) / prem * 100, 1)
        if out["theta_pct_day"] >= 10:
            out["checks"].append("theta eats %.0f%% of the premium per day: exit by the flat-by time, "
                                 "never carry it overnight" % out["theta_pct_day"])
    if v["atm_iv"] and lg["iv"] > v["atm_iv"] * 1.25:
        out["checks"].append("this strike's IV %.1f%% is far above ATM %.1f%%: you are overpaying; ATM/ITM is cheaper"
                             % (lg["iv"], v["atm_iv"]))
    return out


def describe(p):
    u = p["underlying"]
    lines = ["PLAN %s %s (%s) %s" % (p["symbol"], p["side"], p["direction"], p["date"]),
             "  underlying: entry %s  stop %s (%s)  target %s (%s)  R:R %s" % (
                 u["entry"], u["stop"], u["stop_rule"], u["target"], u["target_rule"], u["rr"]),
             "  flat by %s IST%s" % (p["flat_by"], "  (index EXPIRY DAY: theta is brutal)" if p["expiry_day"] else "")]
    o = p.get("option")
    if o:
        lines.append("  option: %s %s %s (%s, expiry %s)  premium %s  stop %s  target %s  lot %s" % (
            p["symbol"], int(o["strike"]) if o["strike"] == int(o["strike"]) else o["strike"], o["type"], o["mode"],
            o["expiry"], o["premium"], o["stop"], o["target"], o["lot"]))
        lines.append("  per lot: risk %s, reward %s  (greeks %s; time decay not included)" % (
            m.inr(o["risk_per_lot"]), m.inr(o["reward_per_lot"]), o["greeks"]))
        vv = o.get("vol") or {}
        if vv.get("iv"):
            mv = vv.get("move_rest_of_day") or vv.get("move_one_day")
            lines.append("  volatility: strike IV %.1f%% (ATM %.1f%%), priced move +/-%s %s, target = %s sigma (touch odds ~%s%%), "
                         "theta %s/day%s" % (vv["iv"], vv.get("atm_iv") or 0, mv,
                                             "rest of today" if vv.get("move_rest_of_day") else "per session",
                                             vv.get("target_sigma", "?"), vv.get("touch_odds_pct", "?"), vv.get("theta_day"),
                                             " (%.1f%% of premium)" % vv["theta_pct_day"] if vv.get("theta_pct_day")
                                             else ""))
    else:
        lines.append("  no option chain given: pass --chain to pick the strike and premium levels")
    for c in p.get("checks", []):
        lines.append("  CHECK: " + c)
    for pr in p["problems"]:
        lines.append("  PROBLEM: " + pr)
    if not p["problems"]:
        lines.append("  Next: /india-timemachine, then /india-budget.")
    return "\n".join(lines)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = a.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--symbol")
    p.add_argument("--side", choices=["CE", "PE", "ce", "pe"])
    p.add_argument("--entry", type=float)
    p.add_argument("--stop", default="or-mid")
    p.add_argument("--target", default="1.5R")
    p.add_argument("--strike")
    p.add_argument("--chain", help="option chain JSON (INDmoney get_indian_stocks_option_chain)")
    p.add_argument("--atr", type=float, help="daily ATR for atr:k stops")
    p.add_argument("--now")
    p.add_argument("--config")
    p.add_argument("--write", action="store_true")
    p.add_argument("--json", action="store_true")
    args = a.parse_args(argv)
    cfg = m.load_config(args.config)
    ent = m.read_json(m.tpath("entry.json"), None)
    sym = args.symbol or (ent or {}).get("symbol")
    side = args.side or (ent or {}).get("side")
    entry = args.entry or (ent or {}).get("price")
    if not (sym and side and entry):
        raise SystemExit("need --symbol, --side and --entry, or a triggered trader/entry.json")
    if ent and ent.get("symbol") != m.norm_symbol(sym):
        ent = None
    chain = m.parse_chain(m.read_json(args.chain)) if args.chain else None
    doc = plan(sym, side, float(entry), args.stop, args.target, chain, ent, args.strike, args.atr,
               m.now_ist(args.now), cfg)
    if args.write and not doc["problems"]:
        m.write_json(m.tpath("plan.json"), doc)
    print(m.json.dumps(doc, indent=2) if args.json else describe(doc))
    if args.write and doc["problems"]:
        print("  Not written: fix the problems first.")
    return 0 if not doc["problems"] else 2


if __name__ == "__main__":
    sys.exit(main())
