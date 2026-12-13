"""india_market.py - shared engine for the India Day Trader skills.

Standard library only (Python 3.8+). Every skill folder carries its own copy
of this file, so each skill works on its own.

What is in here
  - IST clock (UTC+05:30, no daylight saving)
  - NSE / BSE equity & F&O session (09:15-15:30, pre-open 09:00-09:08)
  - MCX session (09:00-23:30 in US summer time, 09:00-23:55 in US winter time)
  - NSE trading holidays 2026 (official circular 212/2025) and 2027 (TENTATIVE)
  - Index option facts: lot size, strike step, weekly/monthly expiry rules
  - Expiry dates with the holiday shift (expiry moves to the previous trading day)
  - Candle loading: INDmoney MCP JSON, Yahoo chart JSON, CSV, or a live Yahoo fetch
  - Option-chain loading: INDmoney MCP option-chain JSON
  - Indicators: VWAP, CPR, opening range, ATR, RSI
  - Option math: Black-76 price/greeks, implied volatility from the premium
    (INDmoney sends iv=0), implied forward, HV20, IV/HV, priced move, OI build-up
  - Charges estimate for an option buy+sell round trip (STT 0.15% from 1 Apr 2026)

Facts checked on 2026-12-10. Lot sizes and charges change: trader/config.json
can override every number here ("lot_sizes", "charges", "extra_holidays").
"""

import csv
import datetime as dt
import gzip
import io
import json
import math
import os
import re
import time
import urllib.error
import urllib.request

IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")
UA = "Mozilla/5.0 (compatible; india-day-trader-skill/1.0)"
TRADER_DIR = os.environ.get("TRADER_DIR", "trader")

# ---------------------------------------------------------------- calendar

# NSE circular 212/2025 (12 Dec 2025): weekday trading holidays, equity + F&O.
NSE_HOLIDAYS = {
    dt.date(2026, 1, 15): "Municipal Corporation election (Maharashtra)",
    dt.date(2026, 1, 26): "Republic Day",
    dt.date(2026, 3, 3): "Holi",
    dt.date(2026, 3, 26): "Shri Ram Navami",
    dt.date(2026, 3, 31): "Shri Mahavir Jayanti",
    dt.date(2026, 4, 3): "Good Friday",
    dt.date(2026, 4, 14): "Dr. Baba Saheb Ambedkar Jayanti",
    dt.date(2026, 5, 1): "Maharashtra Day",
    dt.date(2026, 5, 28): "Bakri Id",
    dt.date(2026, 6, 26): "Muharram",
    dt.date(2026, 9, 14): "Ganesh Chaturthi",
    dt.date(2026, 10, 2): "Mahatma Gandhi Jayanti",
    dt.date(2026, 10, 20): "Dussehra",
    dt.date(2026, 11, 10): "Diwali Balipratipada",
    dt.date(2026, 11, 24): "Guru Nanak Jayanti",
    dt.date(2026, 12, 25): "Christmas",
}
# 2027: NSE had NOT published its circular on 2026-12-10. These dates come from
# the government calendar as reported by brokers and are marked tentative.
NSE_HOLIDAYS_TENTATIVE = {
    dt.date(2027, 1, 26): "Republic Day",
    dt.date(2027, 3, 22): "Holi (tentative)",
    dt.date(2027, 3, 26): "Good Friday",
    dt.date(2027, 4, 14): "Ambedkar Jayanti (tentative)",
    dt.date(2027, 4, 15): "Ram Navami (tentative)",
    dt.date(2027, 4, 19): "Mahavir Jayanti (tentative)",
    dt.date(2027, 5, 17): "Bakri Id (tentative)",
    dt.date(2027, 6, 16): "Muharram (tentative)",
    dt.date(2027, 10, 29): "Diwali Laxmi Pujan, Muhurat session (tentative)",
}
# MCX closes the whole day on these; on the other NSE holidays MCX usually
# keeps the evening session (17:00 onward). Check MCX's own circular.
MCX_FULL_CLOSED = {dt.date(2026, 1, 26), dt.date(2026, 4, 3), dt.date(2026, 10, 2),
                   dt.date(2026, 12, 25), dt.date(2027, 1, 26), dt.date(2027, 3, 26)}

EQ_OPEN, EQ_CLOSE = dt.time(9, 15), dt.time(15, 30)
PRE_OPEN = dt.time(9, 0)
MCX_OPEN, MCX_EVENING = dt.time(9, 0), dt.time(17, 0)


def config_holidays(cfg=None):
    out = {}
    for d in (cfg or {}).get("extra_holidays", []):
        try:
            out[dt.date.fromisoformat(d)] = "holiday (from config)"
        except ValueError:
            pass
    return out


def holiday_name(d, cfg=None):
    for table in (NSE_HOLIDAYS, NSE_HOLIDAYS_TENTATIVE, config_holidays(cfg)):
        if d in table:
            return table[d]
    return None


def is_trading_day(d, exchange="NSE", cfg=None):
    if d.weekday() >= 5:
        return False
    if exchange == "MCX":
        return d not in MCX_FULL_CLOSED and d not in config_holidays(cfg)
    return holiday_name(d, cfg) is None


def calendar_known(d):
    return d.year in (2026, 2027)


def _nth_weekday(year, month, weekday, n):
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(weekday - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def us_dst(d):
    """US daylight time: 2nd Sunday of March to 1st Sunday of November."""
    return _nth_weekday(d.year, 3, 6, 2) <= d < _nth_weekday(d.year, 11, 6, 1)


def session(d, exchange="NSE", cfg=None):
    """(open, close) as IST datetimes, or None when closed all day."""
    if not is_trading_day(d, exchange, cfg):
        return None
    if exchange == "MCX":
        close = dt.time(23, 30) if us_dst(d) else dt.time(23, 55)
        start = MCX_EVENING if holiday_name(d, cfg) else MCX_OPEN
        return (dt.datetime.combine(d, start, IST), dt.datetime.combine(d, close, IST))
    return (dt.datetime.combine(d, EQ_OPEN, IST), dt.datetime.combine(d, EQ_CLOSE, IST))


def now_ist(text=None):
    """Current IST time, or a pinned one: '2026-12-10 10:15'."""
    if text:
        t = dt.datetime.strptime(text.strip(), "%Y-%m-%d %H:%M")
        return t.replace(tzinfo=IST)
    return dt.datetime.now(IST)


def market_status(now, exchange="NSE", cfg=None):
    d = now.date()
    s = session(d, exchange, cfg)
    if s and s[0] <= now < s[1]:
        return {"open": True, "phase": "open", "closes": s[1].strftime("%H:%M")}
    if s and exchange != "MCX" and dt.datetime.combine(d, PRE_OPEN, IST) <= now < s[0]:
        return {"open": False, "phase": "pre-open", "opens": s[0].strftime("%H:%M")}
    nxt = next_open(now, exchange, cfg)
    phase = "before open" if s and now < s[0] else ("closed" if s else "holiday/weekend")
    return {"open": False, "phase": phase, "next_open": nxt.strftime("%a %d %b %H:%M") if nxt else None,
            "holiday": holiday_name(d, cfg)}


def next_open(now, exchange="NSE", cfg=None):
    d = now.date()
    for i in range(0, 15):
        day = d + dt.timedelta(days=i)
        s = session(day, exchange, cfg)
        if s and s[0] > now:
            return s[0]
    return None


def prev_trading_day(d, exchange="NSE", cfg=None):
    for i in range(1, 15):
        day = d - dt.timedelta(days=i)
        if is_trading_day(day, exchange, cfg):
            return day
    return None

# ---------------------------------------------------------------- instruments

# Checked 2026-12-10: Nifty weekly expires Tuesday (NSE), Sensex weekly Thursday
# (BSE); Bank Nifty and the other NSE indices are monthly only (last Tuesday).
INDICES = {
    "NIFTY": {"yahoo": "^NSEI", "exchange": "NSE", "segment": "NSE_FNO", "lot": 65, "step": 50,
              "weekly": 1, "monthly": 1, "names": ["NIFTY 50", "NIFTY50", "NIFTY"]},
    "BANKNIFTY": {"yahoo": "^NSEBANK", "exchange": "NSE", "segment": "NSE_FNO", "lot": 30, "step": 100,
                  "weekly": None, "monthly": 1, "names": ["NIFTY BANK", "BANK NIFTY", "BANKNIFTY"]},
    "SENSEX": {"yahoo": "^BSESN", "exchange": "BSE", "segment": "BSE_FNO", "lot": 20, "step": 100,
               "weekly": 3, "monthly": 3, "names": ["SENSEX", "BSE SENSEX"]},
}
# MCX options lot = futures lot of the same contract. Mini futures trade, their
# options are not assumed here.
MCX = {
    "CRUDEOIL": {"lot": 100, "step": 50, "unit": "bbl"},
    "CRUDEOILM": {"lot": 10, "step": 50, "unit": "bbl"},
    "NATURALGAS": {"lot": 1250, "step": 5, "unit": "mmBtu"},
    "NATGASMINI": {"lot": 250, "step": 5, "unit": "mmBtu"},
    "GOLDM": {"lot": 10, "step": 100, "unit": "10g"},
    "SILVERM": {"lot": 5, "step": 250, "unit": "kg"},
}


def norm_symbol(sym):
    s = sym.strip().upper().replace(" ", "")
    for key, info in INDICES.items():
        if s == key or s in [n.replace(" ", "") for n in info["names"]]:
            return key
    return s.replace(".NS", "").replace(".BO", "")


def kind_of(sym):
    s = norm_symbol(sym)
    if s in INDICES:
        return "index"
    if s in MCX:
        return "mcx"
    return "stock"


def exchange_of(sym):
    s = norm_symbol(sym)
    if s in INDICES:
        return INDICES[s]["exchange"]
    return "MCX" if s in MCX else "NSE"


def yahoo_symbol(sym):
    s = norm_symbol(sym)
    if s in INDICES:
        return INDICES[s]["yahoo"]
    if s in MCX:
        return None          # no free MCX feed; use the INDmoney/Dhan connector
    return s.replace("&", "%26") + ".NS"


def lot_size(sym, cfg=None, chain=None):
    s = norm_symbol(sym)
    over = (cfg or {}).get("lot_sizes", {})
    if s in over:
        return int(over[s])
    if chain and chain.get("lot"):
        return int(chain["lot"])
    if s in INDICES:
        return INDICES[s]["lot"]
    if s in MCX:
        return MCX[s]["lot"]
    return None


def strike_step(sym, price=None, chain=None):
    s = norm_symbol(sym)
    if chain and len(chain.get("rows", [])) > 1:
        ks = sorted(r["strike"] for r in chain["rows"])
        diffs = [b - a for a, b in zip(ks, ks[1:]) if b > a]
        if diffs:
            return min(diffs)
    if s in INDICES:
        return INDICES[s]["step"]
    if s in MCX:
        return MCX[s]["step"]
    if price is None:
        return 10
    for lim, st in ((250, 2.5), (500, 5), (1000, 10), (2500, 20), (5000, 50), (10000, 100)):
        if price < lim:
            return st
    return 250


def _last_weekday_of_month(year, month, weekday):
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    d = nxt - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


def _shift_back(d, exchange, cfg):
    while not is_trading_day(d, exchange, cfg):
        d -= dt.timedelta(days=1)
    return d


def expiries(sym, start, count=4, cfg=None):
    """Next option expiries (dates) from `start` on, nearest first, with the
    holiday shift to the previous trading day."""
    s = norm_symbol(sym)
    info = INDICES.get(s, {"exchange": "NSE", "weekly": None, "monthly": 1})
    ex, out, d = info["exchange"], set(), start
    if info.get("weekly") is not None:
        wd = info["weekly"]
        d0 = start + dt.timedelta(days=(wd - start.weekday()) % 7)
        for i in range(count + 2):
            e = _shift_back(d0 + dt.timedelta(weeks=i), ex, cfg)
            if e >= start:
                out.add(e)
    m_wd = info.get("monthly", 1)
    y, m = start.year, start.month
    for _ in range(3):
        e = _shift_back(_last_weekday_of_month(y, m, m_wd), ex, cfg)
        if e >= start:
            out.add(e)
        y, m = (y + (m == 12), m % 12 + 1)
    return sorted(out)[:count]


def is_expiry_day(sym, d, cfg=None):
    e = expiries(sym, d, 1, cfg)
    return bool(e) and e[0] == d

# ---------------------------------------------------------------- data i/o


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, doc):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def tpath(*parts):
    return os.path.join(TRADER_DIR, *parts)


def load_config(path=None):
    cfg = read_json(path or tpath("config.json"), {}) or {}
    return cfg


def _parse_time(v):
    if isinstance(v, (int, float)):
        return dt.datetime.fromtimestamp(v, IST)
    s = str(v).strip().replace("T", " ")
    s = re.sub(r"(\+05:?30|Z)$", "", s)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d-%m-%Y %H:%M", "%d-%b-%Y"):
        try:
            return dt.datetime.strptime(s, fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    raise ValueError("unknown time format: %r" % v)


def _bar(t, o, h, l, c, v):
    return {"t": t, "o": float(o), "h": float(h), "l": float(l), "c": float(c), "v": float(v or 0)}


def parse_candles(doc):
    """Accepts INDmoney get_indian_stocks_ohlc JSON, Yahoo v8 chart JSON, a plain
    list of {datetime|time|t, open, high, low, close, volume}, or CSV text."""
    if isinstance(doc, str):
        s = doc.lstrip()
        if s.startswith("{") or s.startswith("["):
            doc = json.loads(s)
        else:
            rows = list(csv.DictReader(io.StringIO(doc)))
            doc = rows
    if isinstance(doc, dict) and "chart" in doc:
        res = (doc["chart"].get("result") or [None])[0]
        if not res:
            return []
        q = res["indicators"]["quote"][0]
        out = []
        for i, ts in enumerate(res.get("timestamp") or []):
            if q["close"][i] is None or q["open"][i] is None:
                continue
            out.append(_bar(dt.datetime.fromtimestamp(ts, IST), q["open"][i], q["high"][i], q["low"][i],
                            q["close"][i], (q.get("volume") or [0] * (i + 1))[i]))
        return out
    if isinstance(doc, dict):
        doc = doc.get("candles") or doc.get("data") or doc.get("bars") or []
    out = []
    for r in doc:
        r = {k.lower(): v for k, v in r.items()}
        t = r.get("datetime_ist") or r.get("datetime") or r.get("time") or r.get("t") or r.get("date")
        out.append(_bar(_parse_time(t), r.get("open", r.get("o")), r.get("high", r.get("h")),
                        r.get("low", r.get("l")), r.get("close", r.get("c")), r.get("volume", r.get("v", 0))))
    out.sort(key=lambda b: b["t"])
    return out


def load_candles(path):
    raw = open(path, "rb").read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return parse_candles(raw.decode("utf-8"))


def fetch_yahoo(sym, rng="5d", interval="5m", timeout=20):
    """Free, unofficial and delayed. Often blocked in sandboxes: then save the
    candles from the INDmoney/Dhan connector to a file and pass --input."""
    ys = yahoo_symbol(sym)
    if not ys:
        raise RuntimeError("%s has no free Yahoo feed; pass --input from your broker/INDmoney connector" % sym)
    last = None
    for host in ("query2", "query1"):
        url = "https://%s.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=%s" % (
            host, urllib.request.quote(ys, safe="%"), rng, interval)
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return parse_candles(body.decode("utf-8"))
        except (urllib.error.URLError, OSError) as e:
            last = e
            time.sleep(0.5)
    raise RuntimeError("Yahoo fetch failed for %s: %s" % (sym, last))


def get_candles(sym, input_path=None, rng="5d", interval="5m"):
    if input_path:
        return load_candles(input_path)
    return fetch_yahoo(sym, rng, interval)


def by_day(bars):
    days = {}
    for b in bars:
        days.setdefault(b["t"].date(), []).append(b)
    return days


def daily_from_intraday(bars):
    out = []
    for d, bs in sorted(by_day(bars).items()):
        out.append({"t": bs[0]["t"], "o": bs[0]["o"], "h": max(b["h"] for b in bs), "l": min(b["l"] for b in bs),
                    "c": bs[-1]["c"], "v": sum(b["v"] for b in bs)})
    return out


def bar_minutes(bars):
    for a, b in zip(bars, bars[1:]):
        m = (b["t"] - a["t"]).total_seconds() / 60
        if 0 < m <= 60:
            return int(m)
    return 5

# ---------------------------------------------------------------- option chain


def parse_chain(doc):
    """Normalise an INDmoney get_indian_stocks_option_chain result (or a list of
    rows with strike/ce/pe) into {spot, expiry, lot, pcr, rows:[...]}."""
    if isinstance(doc, str):
        doc = json.loads(doc)
    ent = doc.get("entity_details", {})
    rows, lot = [], None
    for r in doc.get("option_chain_data", doc.get("rows", [])):
        row = {"strike": float(r.get("strike_price", r.get("strike")))}
        for side, key in (("ce", "call_data"), ("pe", "put_data")):
            d = r.get(key) or r.get(side) or {}
            lot = lot or d.get("lot_size")
            bid = d.get("buy_price", d.get("bp", d.get("bid")))
            ask = d.get("sell_price", d.get("sp", d.get("ask")))
            row[side] = {"ltp": d.get("current_price", d.get("ltp")), "oi": d.get("oi", 0) or 0,
                         "oi_chg_pct": d.get("oi_change"), "chg_pct": d.get("perc_change"), "vol": d.get("volume", d.get("v", 0)) or 0,
                         "iv": d.get("iv"), "delta": d.get("delta"), "theta": d.get("theta"),
                         "gamma": d.get("gamma"), "bid": bid, "ask": ask,
                         "trend": d.get("oi_trend_tag"), "id": d.get("derivative_id"), "slug": d.get("slug")}
        rows.append(row)
    rows.sort(key=lambda x: x["strike"])
    return {"name": ent.get("name"), "spot": ent.get("live_price", doc.get("spot")),
            "prev_close": ent.get("previous_close"), "expiry": doc.get("selected_expiry", doc.get("expiry")),
            "expiries": doc.get("expiry_list", []), "lot": lot, "pcr": ent.get("overall_pcr_string"),
            "rows": rows}


def chain_summary(ch):
    rows = ch["rows"]
    if not rows:
        return {}
    ce_oi = sum(r["ce"]["oi"] for r in rows)
    pe_oi = sum(r["pe"]["oi"] for r in rows)
    call_wall = max(rows, key=lambda r: r["ce"]["oi"])
    put_wall = max(rows, key=lambda r: r["pe"]["oi"])
    # max pain over the strikes in view
    def pain(k):
        return sum(max(0, k - r["strike"]) * r["ce"]["oi"] + max(0, r["strike"] - k) * r["pe"]["oi"] for r in rows)
    mp = min(rows, key=lambda r: pain(r["strike"]))["strike"]
    spot = ch.get("spot")
    atm = min(rows, key=lambda r: abs(r["strike"] - spot))["strike"] if spot else None
    straddle = None
    if atm is not None:
        a = [r for r in rows if r["strike"] == atm][0]
        if a["ce"]["ltp"] and a["pe"]["ltp"]:
            straddle = round(a["ce"]["ltp"] + a["pe"]["ltp"], 2)
    return {"pcr_in_view": round(pe_oi / ce_oi, 2) if ce_oi else None, "call_wall": call_wall["strike"],
            "put_wall": put_wall["strike"], "max_pain": mp, "atm": atm, "atm_straddle": straddle}


def pick_strike(ch, side, mode="ATM", spot=None):
    """side 'CE'/'PE'; mode ATM, ITM1, OTM1, OTM2. Returns the chain row's leg."""
    rows = ch["rows"]
    spot = spot or ch.get("spot")
    ks = [r["strike"] for r in rows]
    atm_i = min(range(len(ks)), key=lambda i: abs(ks[i] - spot))
    shift = {"ATM": 0, "ITM1": -1, "OTM1": 1, "OTM2": 2}[mode.upper()]
    if side.upper() == "PE":
        shift = -shift
    i = max(0, min(len(ks) - 1, atm_i + shift))
    r = rows[i]
    leg = dict(r["ce" if side.upper() == "CE" else "pe"])
    leg["strike"] = r["strike"]
    leg["side"] = side.upper()
    return leg

# ---------------------------------------------------------------- option math
# Black-76 on the forward implied by put-call parity at the ATM strike, so the
# futures basis / dividends are already inside the price. Ideas adapted from the
# MIT-licensed Vikalp options lab (github.com/biranjan01/vikalp): IV solved from
# the premium, then greeks and probabilities from that IV.

RISK_FREE = 0.065          # ~ Indian 91-day T-bill; trader/config.json "risk_free" overrides


def _ncdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _npdf(x):
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def expiry_datetime(expiry, exchange="NSE", cfg=None):
    """'20261215' / '2026-12-15' / date -> the expiry's closing time (IST)."""
    if isinstance(expiry, dt.datetime):
        return expiry
    if isinstance(expiry, dt.date):
        d = expiry
    else:
        d = dt.datetime.strptime(str(expiry).replace("-", "")[:8], "%Y%m%d").date()
    s = session(d, exchange, cfg)
    return s[1] if s else dt.datetime.combine(d, EQ_CLOSE, IST)


def years_to_expiry(expiry, now, exchange="NSE", cfg=None):
    """Calendar time left in years (floor: 5 minutes, so expiry-day math stays finite)."""
    secs = (expiry_datetime(expiry, exchange, cfg) - now).total_seconds()
    return max(secs, 300.0) / (365.0 * 86400.0)


def b76_price(F, K, t, iv, right, r=RISK_FREE):
    if t <= 0 or iv <= 0:
        intrinsic = max(0.0, F - K) if right == "C" else max(0.0, K - F)
        return intrinsic * math.exp(-r * max(t, 0))
    sd = iv * math.sqrt(t)
    d1 = (math.log(F / K) + 0.5 * sd * sd) / sd
    d2 = d1 - sd
    df = math.exp(-r * t)
    if right == "C":
        return df * (F * _ncdf(d1) - K * _ncdf(d2))
    return df * (K * _ncdf(-d2) - F * _ncdf(-d1))


def b76_greeks(F, K, t, iv, right, r=RISK_FREE):
    """delta, gamma (per 1 point), theta (premium per calendar day), vega (per 1 IV point),
    prob_itm (risk-neutral chance of expiring in the money)."""
    sd = iv * math.sqrt(t)
    d1 = (math.log(F / K) + 0.5 * sd * sd) / sd
    d2 = d1 - sd
    df = math.exp(-r * t)
    call = right == "C"
    delta = df * (_ncdf(d1) if call else _ncdf(d1) - 1.0)
    gamma = df * _npdf(d1) / (F * sd)
    theta = -(F * df * _npdf(d1) * iv) / (2.0 * math.sqrt(t)) / 365.0
    vega = F * df * _npdf(d1) * math.sqrt(t) / 100.0
    return {"delta": round(delta, 3), "gamma": round(gamma, 6), "theta": round(theta, 2),
            "vega": round(vega, 2), "prob_itm": round(_ncdf(d2) if call else _ncdf(-d2), 3)}


def implied_vol(price, F, K, t, right, r=RISK_FREE, lo=0.005, hi=5.0):
    """Solve IV (decimal) from the option's premium; None when the price is below
    intrinsic value or otherwise has no solution."""
    if not price or price <= 0 or not F or t <= 0:
        return None
    if price < b76_price(F, K, t, lo, right, r) - 1e-9 or price > b76_price(F, K, t, hi, right, r):
        return None
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if b76_price(F, K, t, mid, right, r) > price:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-6:
            break
    return 0.5 * (lo + hi)


def implied_forward(ch, t, r=RISK_FREE):
    """Forward from put-call parity at the strike where call and put premiums are closest."""
    best = None
    for row in ch["rows"]:
        c, p = row["ce"].get("ltp"), row["pe"].get("ltp")
        if c and p and (best is None or abs(c - p) < abs(best[1] - best[2])):
            best = (row["strike"], c, p)
    if best:
        return best[0] + (best[1] - best[2]) * math.exp(r * t)
    spot = ch.get("spot")
    return spot * math.exp(r * t) if spot else None


def hist_vol(daily, n=20):
    """Annualised close-to-close volatility of the last n daily returns (decimal)."""
    closes = [b["c"] for b in daily if b.get("c")]
    if len(closes) < n + 1:
        return None
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - n, len(closes))]
    mu = sum(rets) / n
    var = sum((x - mu) ** 2 for x in rets) / (n - 1)
    return math.sqrt(var) * math.sqrt(252.0)


def priced_move(spot, iv, t_years=None, minutes_left=None, session_minutes=375):
    """1-sigma (68%) move the option market prices: to expiry (calendar t) or for the rest
    of today's session (trading-time convention: one session = 1/252 of a year)."""
    if not (spot and iv):
        return None
    if minutes_left is not None:
        frac = max(0.0, min(1.0, minutes_left / float(session_minutes)))
        return spot * iv * math.sqrt(frac / 252.0)
    return spot * iv * math.sqrt(t_years)


OI_READ = {  # (option, tag) -> what it says about the underlying
    ("CE", "long build-up"): "bullish", ("CE", "short build-up"): "bearish (writers defend above)",
    ("CE", "short covering"): "bullish (call writers exiting)", ("CE", "long unwinding"): "bearish",
    ("PE", "long build-up"): "bearish", ("PE", "short build-up"): "bullish (writers defend below)",
    ("PE", "short covering"): "bearish (put writers exiting)", ("PE", "long unwinding"): "bullish",
}


def buildup(price_chg, oi_chg):
    """Classic price-vs-OI tag for one option leg (changes in % or points)."""
    if price_chg is None or oi_chg is None or price_chg == 0 or oi_chg == 0:
        return None
    if oi_chg > 0:
        return "long build-up" if price_chg > 0 else "short build-up"
    return "short covering" if price_chg > 0 else "long unwinding"


def _norm_tag(tag):
    t = (tag or "").lower().replace("-", " ").replace("buildup", "build up").strip()
    t = t.replace("build up", "build-up")
    return t or None


def chain_vol(ch, now, cfg=None, exchange="NSE"):
    """IV for every strike (chain IV when > 0, else solved from the premium), the
    forward, ATM IV, put-minus-call skew, the move priced in, and OI build-up tags."""
    cfg = cfg or {}
    r = cfg.get("risk_free", RISK_FREE)
    t = years_to_expiry(ch["expiry"], now, exchange, cfg)
    F = implied_forward(ch, t, r)
    spot = ch.get("spot") or F
    rows = []
    for row in ch["rows"]:
        K = row["strike"]
        out = {"strike": K}
        for side, right in (("ce", "C"), ("pe", "P")):
            leg = row[side]
            iv = leg.get("iv")
            iv = iv / 100.0 if iv and iv > 1.5 else (iv or None)
            src = "chain"
            if not iv:
                iv, src = implied_vol(leg.get("ltp"), F, K, t, right, r), "solved"
            tag = _norm_tag(leg.get("trend")) or buildup(leg.get("chg_pct"), leg.get("oi_chg_pct"))
            out[side] = {"ltp": leg.get("ltp"), "iv": round(iv * 100, 2) if iv else None, "iv_src": src,
                         "oi": leg.get("oi"), "oi_chg_pct": leg.get("oi_chg_pct"), "buildup": tag,
                         "read": OI_READ.get((side.upper(), tag)) if tag else None}
            if iv and F:
                out[side].update(b76_greeks(F, K, t, iv, right, r))
        rows.append(out)
    atm = min(rows, key=lambda x: abs(x["strike"] - F))["strike"] if rows and F else None
    a = next((x for x in rows if x["strike"] == atm), None)
    ivs = [v for v in ((a or {}).get("ce", {}).get("iv"), (a or {}).get("pe", {}).get("iv")) if v]
    atm_iv = round(sum(ivs) / len(ivs), 2) if ivs else None
    skew = None
    if a and len(rows) > 4:
        i = rows.index(a)
        lo, hi = rows[max(0, i - 2)], rows[min(len(rows) - 1, i + 2)]
        if lo["pe"].get("iv") and hi["ce"].get("iv"):
            skew = round(lo["pe"]["iv"] - hi["ce"]["iv"], 2)
    s = session(now.date(), exchange, cfg)
    mins_left = None
    if s and s[0] <= now <= s[1]:
        mins_left = (s[1] - now).total_seconds() / 60.0
    sess_min = ((s[1] - s[0]).total_seconds() / 60.0) if s else 375
    return {"name": ch.get("name"), "spot": spot, "forward": round(F, 2) if F else None,
            "expiry": ch.get("expiry"), "days_left": round(t * 365, 2), "atm": atm, "atm_iv": atm_iv,
            "put_skew": skew,
            "move_to_expiry": round(priced_move(spot, atm_iv / 100.0, t), 1) if atm_iv else None,
            "move_rest_of_day": round(priced_move(spot, atm_iv / 100.0, minutes_left=mins_left,
                                                  session_minutes=sess_min), 1)
            if atm_iv and mins_left else None,
            "move_one_day": round(spot * atm_iv / 100.0 / math.sqrt(252.0), 1) if atm_iv else None,
            "risk_free": r, "rows": rows}


def iv_hv_read(atm_iv, hv):
    """Option BUYER's read of implied vs realised volatility (both in %)."""
    if not (atm_iv and hv):
        return None, None
    ratio = round(atm_iv / hv, 2)
    if ratio < 0.9:
        txt = "cheap: options price less movement than the market has been making (good for buyers)"
    elif ratio <= 1.25:
        txt = "fair: premium roughly matches recent movement"
    else:
        txt = ("expensive: buyers pay for movement the market has not been making; prefer ITM, "
               "smaller size, or skip (IV crush risk after events)")
    return ratio, txt


# ---------------------------------------------------------------- indicators


def vwap(bars):
    pv = vol = 0.0
    out = []
    for b in bars:
        tp = (b["h"] + b["l"] + b["c"]) / 3
        w = b["v"] if b["v"] > 0 else 1.0       # indices carry no volume: equal weights
        pv += tp * w
        vol += w
        out.append(pv / vol)
    return out


def cpr(prev_h, prev_l, prev_c):
    p = (prev_h + prev_l + prev_c) / 3
    bc = (prev_h + prev_l) / 2
    tc = 2 * p - bc
    lo, hi = min(bc, tc), max(bc, tc)
    rng = prev_h - prev_l
    return {"pivot": round(p, 2), "bc": round(lo, 2), "tc": round(hi, 2),
            "width_pct": round((hi - lo) / p * 100, 3),
            "r1": round(2 * p - prev_l, 2), "s1": round(2 * p - prev_h, 2),
            "r2": round(p + rng, 2), "s2": round(p - rng, 2)}


def opening_range(day_bars, minutes=15):
    if not day_bars:
        return None
    start = day_bars[0]["t"]
    end = start + dt.timedelta(minutes=minutes)
    inside = [b for b in day_bars if b["t"] < end]
    if not inside:
        return None
    return {"high": max(b["h"] for b in inside), "low": min(b["l"] for b in inside), "end": end}


def atr(daily, n=14):
    trs = []
    for a, b in zip(daily, daily[1:]):
        trs.append(max(b["h"] - b["l"], abs(b["h"] - a["c"]), abs(b["l"] - a["c"])))
    if not trs:
        return None
    trs = trs[-n:]
    return sum(trs) / len(trs)


def rsi(closes, n=14):
    if len(closes) <= n:
        return None
    gains = losses = 0.0
    for a, b in zip(closes[-n - 1:], closes[-n:]):
        d = b - a
        gains += max(d, 0)
        losses += max(-d, 0)
    if losses == 0:
        return 100.0
    rs = gains / losses
    return round(100 - 100 / (1 + rs), 1)


def premium_move(delta, gamma, d_spot):
    """Option price change for an underlying move (delta-gamma, no theta)."""
    gamma = gamma or 0.0
    return delta * d_spot + 0.5 * gamma * d_spot * d_spot

# ---------------------------------------------------------------- charges

DEFAULT_CHARGES = {
    "brokerage_per_order": 20.0,       # flat ₹ per executed order (Dhan/IIFL style)
    "stt_sell_pct": 0.15,             # options: % of premium on the sell side, from 1 Apr 2026
    "txn_pct": {"NSE": 0.03503, "BSE": 0.0325, "MCX": 0.0418},   # exchange charge % of premium
    "sebi_per_crore": 10.0,
    "stamp_buy_pct": 0.003,
    "gst_pct": 18.0,
}


def round_trip_charges(premium_buy, premium_sell, qty, exchange="NSE", cfg=None, commodity=False):
    c = dict(DEFAULT_CHARGES)
    c.update((cfg or {}).get("charges", {}))
    buy_v, sell_v = premium_buy * qty, premium_sell * qty
    turnover = buy_v + sell_v
    brokerage = 2 * c["brokerage_per_order"]
    stt = sell_v * (0.05 if commodity else c["stt_sell_pct"]) / 100     # CTT on MCX options 0.05%
    txn = turnover * c["txn_pct"].get(exchange, 0.035) / 100
    sebi = turnover * c["sebi_per_crore"] / 1e7
    stamp = buy_v * c["stamp_buy_pct"] / 100
    gst = (brokerage + txn + sebi) * c["gst_pct"] / 100
    total = brokerage + stt + txn + sebi + stamp + gst
    return {"total": round(total, 2), "brokerage": brokerage, "stt": round(stt, 2), "txn": round(txn, 2),
            "gst": round(gst, 2), "stamp": round(stamp, 2), "sebi": round(sebi, 2)}

# ---------------------------------------------------------------- formatting


def inr(x):
    if x is None:
        return "-"
    neg = x < 0
    x = abs(x)
    whole = int(round(x))
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if neg else "") + "₹" + s


def r2(x):
    return None if x is None else round(float(x) + 0.0, 2)


def tick_round(x, tick=0.05, down=False):
    q = x / tick
    q = math.floor(q + 1e-9) if down else round(q)
    return round(q * tick, 2)


DISCLAIMER = ("Educational tooling, not investment advice. Most retail F&O traders lose money "
              "(SEBI study). You decide, and talk to a SEBI-registered adviser if you need advice.")
