#!/usr/bin/env python3
"""Synthetic offline fixtures: 5-minute NIFTY bars for 25 sessions ending on a
given day, a matching option chain in INDmoney format, and daily candles."""
import datetime as dt
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))
import india_market as m  # noqa: E402


def sessions(end, n, ex="NSE"):
    out, d = [], end
    while len(out) < n:
        if m.is_trading_day(d, ex):
            out.append(d)
        d -= dt.timedelta(days=1)
    return sorted(out)


def make_bars(end=dt.date(2026, 12, 10), n=25, start=25900.0, seed=7, breakout_today=True):
    rnd = random.Random(seed)
    bars, px = [], start
    for d in sessions(end, n):
        t = dt.datetime.combine(d, dt.time(9, 15))
        for i in range(75):
            drift = 0.0
            if d == end and breakout_today and 3 <= i <= 12:
                drift = 9.0
            o = px
            c = o + rnd.gauss(drift, 14)
            h = max(o, c) + abs(rnd.gauss(0, 6))
            l = min(o, c) - abs(rnd.gauss(0, 6))
            bars.append({"datetime_ist": (t + dt.timedelta(minutes=5 * i)).strftime("%Y-%m-%d %H:%M:%S"),
                         "open": round(o, 2), "high": round(h, 2), "low": round(l, 2), "close": round(c, 2),
                         "volume": 0})
            px = c
    return {"ind_key": "INDI00012", "interval": "5minute", "candles": bars}


def make_chain(spot, lot=65, step=50, expiry="20261215"):
    rows = []
    atm = round(spot / step) * step
    for k in range(int(atm - 7 * step), int(atm + 8 * step), step):
        mny = (spot - k) / 250.0
        dc = max(0.03, min(0.97, 0.5 + mny * 0.45))
        ce = max(0.5, max(0, spot - k) + 160 * (1 - abs(spot - k) / 900))
        pe = max(0.5, max(0, k - spot) + 160 * (1 - abs(spot - k) / 900))
        rows.append({"strike_price": k,
                     "call_data": {"current_price": round(ce, 2), "oi": 1000000 + (k > spot) * 3000000,
                                   "delta": round(dc, 2), "gamma": 0.0009, "theta": -15, "lot_size": lot,
                                   "buy_price": round(ce - 0.3, 2), "sell_price": round(ce + 0.3, 2),
                                   "slug": "nifty-15-dec-%d-call" % k},
                     "put_data": {"current_price": round(pe, 2), "oi": 1000000 + (k < spot) * 3000000,
                                  "delta": round(dc - 1, 2), "gamma": 0.0009, "theta": -15, "lot_size": lot,
                                  "buy_price": round(pe - 0.3, 2), "sell_price": round(pe + 0.3, 2),
                                  "slug": "nifty-15-dec-%d-put" % k}})
    return {"entity_details": {"name": "NIFTY 50", "live_price": spot, "overall_pcr_string": "0.90"},
            "selected_expiry": expiry, "expiry_list": [expiry], "option_chain_data": rows}


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "fixtures"
    os.makedirs(out, exist_ok=True)
    b = make_bars()
    json.dump(b, open(os.path.join(out, "NIFTY-5m.json"), "w"))
    bars = m.parse_candles(b)
    today = [x for x in bars if x["t"].date() == dt.date(2026, 12, 10)]
    spot = today[13]["c"]
    json.dump(make_chain(spot), open(os.path.join(out, "NIFTY-chain.json"), "w"))
    daily = [{"datetime_ist": x["t"].strftime("%Y-%m-%d"), "open": x["o"], "high": x["h"], "low": x["l"],
              "close": x["c"], "volume": 1000} for x in m.daily_from_intraday(bars)]
    json.dump({"candles": daily}, open(os.path.join(out, "NIFTY-1d.json"), "w"))
    print("fixtures in", out, "spot at 10:20 =", round(spot, 2))
