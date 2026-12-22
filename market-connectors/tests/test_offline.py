"""Offline tests. The INDmoney fixture is a real Nifty 22-Dec-2026 chain pulled at 08:38 IST (21 Dec close).
The NSE and Dhan fixtures are synthetic, shaped from the repos' / docs' field names, so they prove the parsers
run, NOT that the live APIs still return this shape."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import analytics
import store
from connectors.dhan import parse_dhan
from connectors.indmoney_json import from_indmoney
from connectors.nse_public import parse_nse

# strike: (call ltp, call oi, call oi%chg, put ltp, put oi, put oi%chg)
REAL = {25400: (189.4, 771615, 147.78, 19.4, 7448220, 13.5), 25450: (149.95, 709670, 124.47, 30.6, 5658640, 18.3),
        25500: (116, 4217135, 74.13, 44.85, 10702315, 14.94), 25550: (85.45, 5798520, 851.65, 66.25, 7101120, 50.62),
        25600: (63.15, 16126565, 314.25, 91.55, 8125325, -11.74), 25650: (45.3, 9473880, 608.67, 124.55, 2347085, -38.62),
        25700: (31.4, 13175695, 188.22, 161.85, 3070925, -66.66), 25750: (22.3, 7569120, 152.34, 202.4, 1125150, -71.8),
        25800: (15.5, 14364220, 63.71, 244.35, 3159130, -48.14)}


def indmoney_payload():
    return {"retrieved_at_ist": "2026-12-22 08:38:49", "selected_expiry": "20261222",
            "entity_details": {"live_price": 25562.55},
            "option_chain_data": [{"strike_price": k,
                                   "call_data": {"current_price": v[0], "oi": v[1], "oi_change": v[2], "volume": 1},
                                   "put_data": {"current_price": v[3], "oi": v[4], "oi_change": v[5], "volume": 1}}
                                  for k, v in REAL.items()]}


def test_indmoney_adapter_and_analytics():
    s = from_indmoney(indmoney_payload())
    assert s.expiry == "2026-12-22" and s.spot == 25562.55 and len(s.rows) == 9
    assert analytics.walls(s, 1)["call_walls"][0][0] == 25600       # biggest call OI
    assert analytics.walls(s, 1)["put_walls"][0][0] == 25500        # biggest put OI
    assert analytics.max_pain(s) in REAL
    st = analytics.atm_straddle(s)
    assert st["atm"] == 25550 and abs(st["premium"] - (85.45 + 66.25)) < 1e-6
    r = {r.strike: r for r in s.rows}[25600]
    assert abs(r.call.oi_change - (16126565 - 16126565 / 4.1425)) < 1   # % converted to absolute


def test_store_roundtrip_and_delta():
    s = from_indmoney(indmoney_payload())
    db = store.connect(os.path.join(tempfile.mkdtemp(), "t.db"))
    store.save(db, s)
    s2 = from_indmoney(indmoney_payload())
    for r in s2.rows:
        r.call.oi += 1000
    store.save(db, s2)
    back = store.latest(db, "NIFTY")
    assert len(back.rows) == 9 and back.spot == 25562.55
    prev = store.latest(db, "NIFTY", skip=1)
    assert all(d["call_oi_chg"] == 1000 for d in analytics.oi_delta(prev, back))


def test_nse_parser_synthetic():
    p = {"records": {"underlyingValue": 25562.55, "expiryDates": ["22-Dec-2026", "29-Dec-2026"], "data": [
        {"strikePrice": 25500, "expiryDate": "22-Dec-2026",
         "CE": {"lastPrice": 116, "openInterest": 100, "changeinOpenInterest": 5, "totalTradedVolume": 9, "impliedVolatility": 12},
         "PE": {"lastPrice": 44, "openInterest": 300, "changeinOpenInterest": -5}},
        {"strikePrice": 25500, "expiryDate": "29-Dec-2026", "CE": {"lastPrice": 1}}]}}
    s = parse_nse(p, "NIFTY")
    assert s.expiry == "2026-12-22" and len(s.rows) == 1 and s.rows[0].put.oi == 300
    assert parse_nse(p, "NIFTY", "2026-12-29").rows[0].call.ltp == 1


def test_dhan_parser_synthetic():
    p = {"data": {"last_price": 25562.55, "oc": {"25500.000000": {
        "ce": {"last_price": 116, "oi": 100, "previous_oi": 60, "volume": 5, "implied_volatility": 11, "greeks": {"delta": .65}},
        "pe": {"last_price": 44, "oi": 300, "previous_oi": 330}}}}}
    s = parse_dhan(p, "NIFTY", "2026-12-22")
    r = s.rows[0]
    assert r.strike == 25500 and r.call.oi_change == 40 and r.put.oi_change == -30 and r.call.delta == .65


def test_yahoo_parser_synthetic():
    from connectors.yahoo_quotes import parse_chart
    q = parse_chart({"chart": {"result": [{"meta": {"regularMarketPrice": 25562.55, "chartPreviousClose": 25728.55,
                                                    "regularMarketDayHigh": 25761.15, "regularMarketDayLow": 25532.85}}]}}, "^NSEI")
    assert q["change_pct"] == -0.65 and q["delayed"]


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok", n)
    s = from_indmoney(indmoney_payload())
    print(analytics.summary(s))
