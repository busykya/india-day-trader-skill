#!/usr/bin/env python3
"""Time Machine (India): replay the rest of the session thousands of times
before you risk a rupee.

1. Monte Carlo: rebuilds the rest of today bar by bar, each bar drawn from the
   SAME time-of-day bar of a random past session (its open-to-high, -low and
   -close moves), starting from the plan's entry. Counts target first, stop
   first, or neither by the flat-by time.
2. History: re-runs the same rule (opening-range break + VWAP + CPR, the stop
   and R-target of the plan) on every past session in the data.
3. Option view: converts each outcome to premium with the plan's delta/gamma,
   minus time decay (theta per day spread over the session).

  python3 timemachine.py run --input nifty_5m.json --write             # plan from trader/plan.json
  python3 timemachine.py run --input nifty_5m.json --paths 20000 --seed 19

Data: 5-minute bars over as many sessions as you have (INDmoney gives 7 days of
5m; Yahoo gives ~60 days when reachable). Fewer than 10 past sessions = a
warning: the odds are rough. A simulation, not a prediction.
"""
import argparse
import datetime as dt
import os
import random
import sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, "..", "common")]  # own copy first, repo's common/ second
import india_market as m  # noqa: E402


def slot_of(t, mins):
    return ((t.hour * 60 + t.minute) - (9 * 60 + 15)) // mins


def build_library(days, today, mins):
    lib = {}
    for d, bs in days.items():
        if d >= today:
            continue
        for b in bs:
            if b["o"] <= 0:
                continue
            lib.setdefault(slot_of(b["t"], mins), []).append(
                ((b["h"] - b["o"]) / b["o"], (b["l"] - b["o"]) / b["o"], (b["c"] - b["o"]) / b["o"]))
    return lib


def simulate(plan, lib, start_slot, end_slot, paths, seed):
    u = plan["underlying"]
    up = plan["side"] == "CE"
    e, s, t = u["entry"], u["stop"], u["target"]
    rnd = random.Random(seed)
    res = {"target": 0, "stop": 0, "open": 0, "closes": [], "exit_px": []}
    for _ in range(paths):
        px = e
        outcome = None
        for slot in range(start_slot, end_slot):
            pool = lib.get(slot)
            if not pool:
                continue
            hi, lo, cl = rnd.choice(pool)
            h, l = px * (1 + hi), px * (1 + lo)
            hit_s = (l <= s) if up else (h >= s)
            hit_t = (h >= t) if up else (l <= t)
            if hit_s and hit_t:
                outcome = "stop"            # both in one bar: assume the worse one first
            elif hit_s:
                outcome = "stop"
            elif hit_t:
                outcome = "target"
            if outcome:
                break
            px = px * (1 + cl)
        if outcome is None:
            outcome = "open"
            res["closes"].append(px)
        res[outcome] += 1
        res["exit_px"].append(s if outcome == "stop" else t if outcome == "target" else px)
    return res


def history(days, today, plan, mins, or_minutes=15, flat_by=None):
    """Same rule on every past session with the same side."""
    up = plan["side"] == "CE"
    k = plan["underlying"]["rr"] or 1.5
    out = {"fired": 0, "target": 0, "stop": 0, "open": 0, "r": []}
    dates = sorted(d for d in days if d < today)
    for i, d in enumerate(dates):
        bs = days[d]
        prev = days.get(dates[i - 1]) if i else None
        rng = m.opening_range(bs, or_minutes)
        if not rng or not prev:
            continue
        c = m.cpr(max(b["h"] for b in prev), min(b["l"] for b in prev), prev[-1]["c"])
        vw = m.vwap(bs)
        entry = None
        for j, b in enumerate(bs):
            if b["t"] < rng["end"] or (flat_by and b["t"].strftime("%H:%M") >= "14:30"):
                continue
            if up and b["c"] > rng["high"] and b["c"] > vw[j] and b["c"] > c["tc"]:
                entry = (j, b["c"])
                break
            if not up and b["c"] < rng["low"] and b["c"] < vw[j] and b["c"] < c["bc"]:
                entry = (j, b["c"])
                break
        if not entry:
            continue
        out["fired"] += 1
        j, e = entry
        stop = (rng["high"] + rng["low"]) / 2
        risk = abs(e - stop)
        if risk <= 0:
            continue
        tgt = e + k * risk if up else e - k * risk
        res = "open"
        last = e
        for b in bs[j + 1:]:
            if flat_by and b["t"].strftime("%H:%M") >= flat_by:
                break
            last = b["c"]
            hs = b["l"] <= stop if up else b["h"] >= stop
            ht = b["h"] >= tgt if up else b["l"] <= tgt
            if hs:
                res = "stop"
                break
            if ht:
                res = "target"
                break
        out[res] += 1
        out["r"].append(-1 if res == "stop" else k if res == "target" else ((last - e) if up else (e - last)) / risk)
    return out


def run(plan, bars, now, paths=10000, seed=19, cfg=None):
    days = m.by_day(bars)
    today = dt.date.fromisoformat(plan["date"])
    mins = m.bar_minutes(bars)
    lib = build_library(days, today, mins)
    past = len([d for d in days if d < today])
    fb = dt.datetime.strptime(plan["flat_by"], "%H:%M")
    end_slot = slot_of(fb, mins)
    start = now if now.date() == today else dt.datetime.combine(today, dt.time(9, 35), m.IST)
    start_slot = max(0, slot_of(start, mins) + 1)
    sim = simulate(plan, lib, start_slot, end_slot, paths, seed)
    hist = history(days, today, plan, mins, flat_by=plan["flat_by"])
    u = plan["underlying"]
    risk = u["risk_points"] or 1
    up = plan["side"] == "CE"
    rs = [((x - u["entry"]) if up else (u["entry"] - x)) / risk for x in sim["exit_px"]]
    doc = {"symbol": plan["symbol"], "side": plan["side"], "paths": paths, "seed": seed,
           "past_sessions": past, "bars_per_slot_min": min((len(v) for v in lib.values()), default=0),
           "from": start.strftime("%H:%M"), "to": plan["flat_by"],
           "target_first_pct": round(100 * sim["target"] / paths, 1),
           "stop_first_pct": round(100 * sim["stop"] / paths, 1),
           "neither_pct": round(100 * sim["open"] / paths, 1),
           "avg_R": round(sum(rs) / len(rs), 3) if rs else None,
           "history": {k: v for k, v in hist.items() if k != "r"},
           "history_avg_R": round(sum(hist["r"]) / len(hist["r"]), 3) if hist["r"] else None}
    o = plan.get("option")
    if o and o.get("premium"):
        slots_left = max(1, end_slot - start_slot)
        session_slots = (6 * 60 + 15) // mins
        theta_cost = abs(o.get("theta") or 0)
        pnl = []
        for x in sim["exit_px"]:
            d = m.premium_move(o["delta"], o.get("gamma") or 0, x - u["entry"])
            pnl.append((d - theta_cost * slots_left / session_slots / 2) * (o["lot"] or 1))
        doc["option_avg_pnl_per_lot"] = round(sum(pnl) / len(pnl), 0)
        doc["option_win_pct"] = round(100 * sum(1 for p in pnl if p > 0) / len(pnl), 1)
    ev = doc["avg_R"] or 0
    if past < 10:
        verdict = "Too little history (%d sessions): treat these odds as rough." % past
    elif ev > 0.15 and doc["target_first_pct"] > doc["stop_first_pct"]:
        verdict = "Edge looks positive on this stock's own recent bars."
    elif ev < -0.1:
        verdict = "Negative expectancy on recent bars: skip or shrink."
    else:
        verdict = "Close to a coin flip: the stop and position size matter more than the signal."
    doc["verdict"] = verdict
    return doc


def describe(d):
    h = d["history"]
    lines = ["TIME MACHINE %s %s  %d paths (seed %d), %s to %s, %d past sessions" % (
        d["symbol"], d["side"], d["paths"], d["seed"], d["from"], d["to"], d["past_sessions"]),
        "  target first %.1f%%   stop first %.1f%%   neither by flat-by %.1f%%   average %sR" % (
            d["target_first_pct"], d["stop_first_pct"], d["neither_pct"], d["avg_R"]),
        "  history: rule fired %d times: %d target, %d stop, %d neither (avg %sR)" % (
            h["fired"], h["target"], h["stop"], h["open"], d["history_avg_R"])]
    if "option_avg_pnl_per_lot" in d:
        lines.append("  option: average %s per lot after time decay, positive in %.1f%% of paths" % (
            m.inr(d["option_avg_pnl_per_lot"]), d["option_win_pct"]))
    lines.append("  " + d["verdict"])
    lines.append("  A simulation from past bars, not a prediction: news, gaps and expiry-day moves are not in it.")
    return "\n".join(lines)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = a.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--input", help="5-minute candles, several sessions")
    p.add_argument("--plan", default=None)
    p.add_argument("--paths", type=int, default=10000)
    p.add_argument("--seed", type=int, default=19)
    p.add_argument("--now")
    p.add_argument("--write", action="store_true")
    p.add_argument("--json", action="store_true")
    args = a.parse_args(argv)
    plan = m.read_json(args.plan or m.tpath("plan.json"))
    if not plan:
        raise SystemExit("no plan: run /india-exit first")
    bars = m.get_candles(plan["symbol"], args.input, "60d", "5m")
    d = run(plan, bars, m.now_ist(args.now), args.paths, args.seed)
    if args.write:
        m.write_json(m.tpath("timemachine.json"), d)
    print(m.json.dumps(d, indent=2) if args.json else describe(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
