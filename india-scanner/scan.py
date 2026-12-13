#!/usr/bin/env python3
"""Chart Scanner (India): finds setups worth watching today.

  python3 scan.py daily --dir candles/          # one daily-candle file per symbol (SYMBOL.json)
  python3 scan.py daily --symbols RELIANCE,HCLTECH,ETERNAL   # live Yahoo daily, if reachable
  python3 scan.py orb --dir intraday/ --at 10:15 # opening-range breaks so far today (5m files)
  python3 scan.py oi --chain nifty.json --chain banknifty.json   # option-chain read
  python3 scan.py vol --chain nifty.json --daily nifty-1d.json    # IV, IV vs HV, priced move
  python3 scan.py daily --dir candles/ --write  # -> trader/watchlist.json

Daily setups (scored): 20-day breakout / breakdown on volume, NR7 (narrowest
range of 7 days), inside day, narrow CPR for tomorrow (< 0.25% wide: trend day
more likely), 3+ day trend with closes at the high/low, RSI(14) stretch,
volume surge (> 2x 20-day average). Option-chain read: PCR, call wall,
put wall, max pain, ATM straddle (the move the market prices in), and an OI
build-up read per strike (price change vs OI change, also where the chain has no tag).
Volatility read (vol): IV of every strike solved from its premium (INDmoney sends
iv=0), ATM IV, put skew, the 1-sigma move priced for the rest of today / one day /
to expiry, HV20 from daily candles and the IV/HV verdict for an option BUYER.
Data: INDmoney get_indian_stocks_ohlc (1day, 1y) or nse-bhavcopy history saved
per symbol; Yahoo .NS when reachable.
"""
import argparse
import datetime as dt
import glob
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, "..", "common")]  # own copy first, repo's common/ second
import india_market as m  # noqa: E402


def daily_setups(sym, d):
    if len(d) < 22:
        return None
    t, prev = d[-1], d[-21:-1]
    hi20, lo20 = max(b["h"] for b in prev), min(b["l"] for b in prev)
    v20 = sum(b["v"] for b in prev) / 20 or 1
    vol_x = t["v"] / v20 if v20 > 1 else None
    rng = [b["h"] - b["l"] for b in d[-7:]]
    c = m.cpr(t["h"], t["l"], t["c"])
    closes = [b["c"] for b in d]
    r = m.rsi(closes)
    tags, score, bias = [], 0, 0
    if t["c"] > hi20:
        tags.append("20-day breakout")
        score += 3
        bias += 1
    if t["c"] < lo20:
        tags.append("20-day breakdown")
        score += 3
        bias -= 1
    if vol_x and vol_x >= 2:
        tags.append("volume %.1fx" % vol_x)
        score += 2
    if rng[-1] == min(rng):
        tags.append("NR7")
        score += 1
    if t["h"] <= d[-2]["h"] and t["l"] >= d[-2]["l"]:
        tags.append("inside day")
        score += 1
    if c["width_pct"] < 0.25:
        tags.append("narrow CPR %.2f%%" % c["width_pct"])
        score += 1
    ups = sum(1 for a, b in zip(d[-4:], d[-3:]) if b["c"] > a["c"])
    if ups == 3 and (t["h"] - t["c"]) <= 0.2 * (t["h"] - t["l"]):
        tags.append("3-day up, closed near high")
        score += 2
        bias += 1
    if ups == 0 and (t["c"] - t["l"]) <= 0.2 * (t["h"] - t["l"]):
        tags.append("3-day down, closed near low")
        score += 2
        bias -= 1
    if r is not None and (r >= 75 or r <= 25):
        tags.append("RSI %s stretched" % r)
        score += 1
    if not tags:
        return None
    chg = (t["c"] - d[-2]["c"]) / d[-2]["c"] * 100
    return {"symbol": sym, "close": m.r2(t["c"]), "chg_pct": round(chg, 2), "score": score,
            "bias": "CE" if bias > 0 else ("PE" if bias < 0 else "either"), "tags": tags,
            "levels": {"prev_high": m.r2(t["h"]), "prev_low": m.r2(t["l"]), "hi20": m.r2(hi20), "lo20": m.r2(lo20),
                       "cpr": [c["bc"], c["tc"]], "r1": c["r1"], "s1": c["s1"]},
            "atr14": m.r2(m.atr(d))}


def orb_scan(sym, bars, at, minutes=15):
    today = at.date()
    tb = [b for b in bars if b["t"].date() == today]
    if not tb:
        return None
    rng = m.opening_range(tb, minutes)
    mins = m.bar_minutes(tb)
    done = [b for b in tb if b["t"] + dt.timedelta(minutes=mins) <= at and b["t"] >= rng["end"]]
    for b in done:
        if b["c"] > rng["high"]:
            return {"symbol": sym, "break": "up", "bias": "CE", "time": b["t"].strftime("%H:%M"), "close": m.r2(b["c"]),
                    "or": [m.r2(rng["low"]), m.r2(rng["high"])],
                    "beyond_pct": round((b["c"] - rng["high"]) / rng["high"] * 100, 2)}
        if b["c"] < rng["low"]:
            return {"symbol": sym, "break": "down", "bias": "PE", "time": b["t"].strftime("%H:%M"),
                    "close": m.r2(b["c"]), "or": [m.r2(rng["low"]), m.r2(rng["high"])],
                    "beyond_pct": round((rng["low"] - b["c"]) / rng["low"] * 100, 2)}
    return None


def buildup_lines(ch, n=8):
    """Strongest OI changes near the money, tagged price-vs-OI with what they say about the underlying."""
    items = []
    for r in ch["rows"]:
        for side in ("ce", "pe"):
            leg = r[side]
            tag = m._norm_tag(leg.get("trend")) or m.buildup(leg.get("chg_pct"), leg.get("oi_chg_pct"))
            if tag:
                items.append((abs(leg.get("oi_chg_pct") or 0) * (leg.get("oi") or 0),
                              "%s %s %s (OI %+.0f%%): %s" % (int(r["strike"]), side.upper(), tag,
                                                             leg.get("oi_chg_pct") or 0,
                                                             m.OI_READ.get((side.upper(), tag), "?"))))
    items.sort(key=lambda x: -x[0])
    return [t for _, t in items[:n]]


def vol_report(chain_file, daily_file, now, cfg):
    ch = m.parse_chain(m.read_json(chain_file))
    sym = m.norm_symbol(ch.get("name") or os.path.basename(chain_file).split(".")[0])
    v = m.chain_vol(ch, now, cfg, m.exchange_of(sym))
    hv = None
    if daily_file:
        d = [b for b in m.load_candles(daily_file) if b["t"].date() < now.date() or now.time() >= dt.time(15, 30)]
        hv = m.hist_vol(d, 20)
    v["hv20"] = round(hv * 100, 2) if hv else None
    v["iv_hv"], v["iv_hv_read"] = m.iv_hv_read(v["atm_iv"], v["hv20"])
    return v


def files(dir_):
    out = {}
    for f in sorted(glob.glob(os.path.join(dir_, "*.json")) + glob.glob(os.path.join(dir_, "*.csv"))):
        sym = os.path.basename(f).split(".")[0].split("-")[0].upper()
        out[sym] = f
    return out


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--now")
    sub = a.add_subparsers(dest="cmd", required=True)
    for name in ("daily", "orb"):
        p = sub.add_parser(name)
        p.add_argument("--dir")
        p.add_argument("--symbols", help="comma list, fetched live from Yahoo")
        p.add_argument("--top", type=int, default=15)
        p.add_argument("--write", action="store_true")
        p.add_argument("--json", action="store_true")
        if name == "orb":
            p.add_argument("--at", help="HH:MM, default now")
            p.add_argument("--or-minutes", type=int, default=15)
    p = sub.add_parser("oi")
    p.add_argument("--chain", action="append", required=True)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("vol")
    p.add_argument("--chain", action="append", required=True)
    p.add_argument("--daily", action="append", default=[], help="daily candles, same order as --chain")
    p.add_argument("--strikes", type=int, default=3, help="strikes each side of ATM to print")
    p.add_argument("--config")
    p.add_argument("--write", action="store_true", help="-> trader/vol.json")
    p.add_argument("--json", action="store_true")
    args = a.parse_args(argv)
    now = m.now_ist(args.now)

    if args.cmd == "vol":
        cfg = m.load_config(args.config)
        out = []
        for i, f in enumerate(args.chain):
            v = vol_report(f, args.daily[i] if i < len(args.daily) else None, now, cfg)
            out.append(v)
            if args.json:
                continue
            print("%s spot %s  forward %s  expiry %s (%.1f days)" % (v["name"], v["spot"], v["forward"],
                                                                     v["expiry"], v["days_left"]))
            if not v["atm_iv"]:
                print("  no IV: premiums missing or below intrinsic value")
                continue
            print("  ATM %s  IV %.2f%%   put skew %s" % (
                int(v["atm"]), v["atm_iv"],
                "%+.2f pts (puts dearer: downside fear)" % v["put_skew"] if (v["put_skew"] or 0) > 0.5 else
                "%+.2f pts (calls dearer: upside chase)" % v["put_skew"] if (v["put_skew"] or 0) < -0.5 else
                "flat" if v["put_skew"] is not None else "n/a"))
            mv = "  priced 1-sigma move (68%%): +/-%s to expiry, +/-%s per session" % (v["move_to_expiry"],
                                                                                     v["move_one_day"])
            if v["move_rest_of_day"]:
                mv += ", +/-%s for the rest of today" % v["move_rest_of_day"]
            print(mv)
            if v["hv20"]:
                print("  HV20 %.2f%%  IV/HV %s: %s" % (v["hv20"], v["iv_hv"], v["iv_hv_read"]))
            else:
                print("  HV20 n/a: pass --daily with 21+ daily candles for the IV vs HV verdict")
            rows = v["rows"]
            ai = [r["strike"] for r in rows].index(v["atm"])
            print("  strike    CE iv  delta  theta/day |  PE iv  delta  theta/day")
            for r in rows[max(0, ai - args.strikes): ai + args.strikes + 1]:
                c, p_ = r["ce"], r["pe"]
                print("  %-8s %6s %6s %9s | %6s %6s %9s" % (
                    int(r["strike"]), c.get("iv") or "-", c.get("delta", "-"), c.get("theta", "-"),
                    p_.get("iv") or "-", p_.get("delta", "-"), p_.get("theta", "-")))
            print("  Buyer's rule: a target further than the move priced for the time you hold needs luck,")
            print("  and theta is charged every day (weekends included) until expiry.")
        if args.write:
            m.write_json(m.tpath("vol.json"), {"created": now.isoformat(),
                                               "items": [{k: x[k] for k in x if k != "rows"} for x in out]})
        if args.json:
            print(m.json.dumps(out, indent=2))
        return 0

    if args.cmd == "oi":
        out = []
        for f in args.chain:
            ch = m.parse_chain(m.read_json(f))
            s = m.chain_summary(ch)
            s.update(name=ch["name"], spot=ch["spot"], expiry=ch["expiry"], pcr=ch["pcr"])
            s["buildup"] = buildup_lines(ch)
            out.append(s)
            if not args.json:
                print("%s spot %s  expiry %s  PCR %s (in view %s)" % (s["name"], s["spot"], s["expiry"], s["pcr"],
                                                                     s["pcr_in_view"]))
                print("  call wall (resistance) %s   put wall (support) %s   max pain %s" % (
                    s["call_wall"], s["put_wall"], s["max_pain"]))
                if s.get("atm_straddle"):
                    print("  ATM %s straddle %s: the market prices about +/-%s by expiry" % (
                        s["atm"], s["atm_straddle"], s["atm_straddle"]))
                for b in s["buildup"]:
                    print("  " + b)
        if args.json:
            print(m.json.dumps(out, indent=2))
        return 0

    syms = {}
    if args.dir:
        syms = files(args.dir)
    elif args.symbols:
        syms = {s.strip().upper(): None for s in args.symbols.split(",") if s.strip()}
    else:
        uni = os.path.join(m.TRADER_DIR, "universe.txt")
        if os.path.exists(uni):
            syms = {l.strip().upper(): None for l in open(uni) if l.strip() and not l.startswith("#")}
    if not syms:
        raise SystemExit("give --dir, --symbols, or a trader/universe.txt")
    hits, errors = [], []
    at = now
    if args.cmd == "orb" and args.at:
        at = dt.datetime.combine(now.date(), dt.datetime.strptime(args.at, "%H:%M").time(), m.IST)
    for sym, f in syms.items():
        try:
            if args.cmd == "daily":
                bars = m.load_candles(f) if f else m.fetch_yahoo(sym, "6mo", "1d")
                bars = [b for b in bars if b["t"].date() <= now.date()]
                h = daily_setups(sym, bars)
            else:
                bars = m.load_candles(f) if f else m.fetch_yahoo(sym, "1d", "5m")
                h = orb_scan(sym, bars, at, args.or_minutes)
            if h:
                hits.append(h)
        except Exception as e:  # keep scanning
            errors.append("%s: %s" % (sym, e))
    key = (lambda h: -h["score"]) if args.cmd == "daily" else (lambda h: -h["beyond_pct"])
    hits.sort(key=key)
    hits = hits[:args.top]
    if args.write:
        m.write_json(m.tpath("watchlist.json"), {"created": now.isoformat(), "scan": args.cmd, "items": hits})
    if args.json:
        print(m.json.dumps({"hits": hits, "errors": errors}, indent=2))
    else:
        print("%s scan, %d symbols, %d setups%s" % (args.cmd.upper(), len(syms), len(hits),
                                                   " at %s" % at.strftime("%H:%M") if args.cmd == "orb" else ""))
        for h in hits:
            if args.cmd == "daily":
                print("  %-12s %9s %+6.2f%%  score %d  %-6s %s" % (h["symbol"], h["close"], h["chg_pct"], h["score"],
                                                                 h["bias"], ", ".join(h["tags"])))
            else:
                print("  %-12s %s %s at %s, close %s (%.2f%% beyond range %s-%s)" % (
                    h["symbol"], h["break"].upper(), h["bias"], h["time"], h["close"], h["beyond_pct"], *h["or"]))
        for e in errors[:5]:
            print("  skipped " + e)
        if hits:
            print("  Next: /india-news on the top names, then /india-entry.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
