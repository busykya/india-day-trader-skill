"""Spot / equity / index / VIX quotes from Yahoo's public chart endpoint (same upstream as Indian-Stock-Market-API).

UNOFFICIAL and DELAYED (index/NSE data is typically 15 min behind, sometimes end-of-day). Fine for a tracker's
spot, India VIX and global cues; do not use it for entries/stops. No OI or option data here.
Symbols: ^NSEI (Nifty), ^NSEBANK, ^BSESN (Sensex), ^INDIAVIX, RELIANCE.NS, USDINR=X, CL=F, ^GSPC, ^DJI, ^IXIC.
"""
from __future__ import annotations

from typing import Optional

from .base import ProviderError, num

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}


def parse_chart(payload: dict, sym: str) -> dict:
    res = ((payload.get("chart") or {}).get("result") or [None])[0]
    if not res:
        raise ProviderError(f"Yahoo: no data for {sym}: {str((payload.get('chart') or {}).get('error'))[:150]}")
    m = res["meta"]
    last, prev = num(m.get("regularMarketPrice")), num(m.get("chartPreviousClose") or m.get("previousClose"))
    return {"symbol": sym, "last": last, "prev_close": prev,
            "change_pct": round((last - prev) / prev * 100, 2) if last is not None and prev else None,
            "day_high": num(m.get("regularMarketDayHigh")), "day_low": num(m.get("regularMarketDayLow")),
            "market_time_epoch": m.get("regularMarketTime"), "delayed": True}


def quote(sym: str, timeout: int = 10) -> dict:
    import requests
    r = requests.get(URL.format(sym=sym), params={"range": "1d", "interval": "1m"}, headers=UA, timeout=timeout)
    if r.status_code != 200:
        raise ProviderError(f"Yahoo {sym} -> HTTP {r.status_code}")
    return parse_chart(r.json(), sym)


def quotes(syms: list[str]) -> dict[str, Optional[dict]]:
    out = {}
    for s in syms:                      # one call per symbol: failures stay isolated
        try:
            out[s] = quote(s)
        except Exception as e:  # noqa: BLE001
            out[s] = {"symbol": s, "error": str(e)}
    return out


GLOBAL_CUES = ["^NSEI", "^BSESN", "^INDIAVIX", "^GSPC", "^DJI", "^IXIC", "USDINR=X", "CL=F", "BZ=F", "^N225"]
