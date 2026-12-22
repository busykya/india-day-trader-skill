"""NSE public option-chain scraper (same source as nse-oi-visualizer), in Python.

UNOFFICIAL: NSE changes this endpoint and bot-protection often. Use as a fallback, not primary.
Set NSE_CHAIN_URL to override the endpoint if NSE moves it.
"""
from __future__ import annotations

import os
import time
from datetime import datetime
from typing import Optional

from .base import ChainSnapshot, Leg, Provider, ProviderError, StrikeRow, num

BASE = "https://www.nseindia.com"
INDICES = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": BASE + "/option-chain",
}


def _expiry_iso(s: str) -> str:
    return datetime.strptime(s, "%d-%b-%Y").strftime("%Y-%m-%d")


def _leg(d: Optional[dict]) -> Leg:
    if not d:
        return Leg()
    # NSE reports OI in contracts (lots * lot size) already.
    return Leg(
        ltp=num(d.get("lastPrice")), oi=num(d.get("openInterest")),
        oi_change=num(d.get("changeinOpenInterest")), volume=num(d.get("totalTradedVolume")),
        iv=num(d.get("impliedVolatility")), bid=num(d.get("bidprice")), ask=num(d.get("askPrice")),
    )


def parse_nse(payload: dict, symbol: str, expiry: Optional[str] = None) -> ChainSnapshot:
    rec = payload.get("records") or {}
    data = rec.get("data") or []
    if not data:
        raise ProviderError("NSE returned no option-chain rows (blocked or endpoint changed)")
    expiries = rec.get("expiryDates") or sorted({d["expiryDate"] for d in data},
                                                key=lambda x: datetime.strptime(x, "%d-%b-%Y"))
    want = expiry and datetime.strptime(expiry, "%Y-%m-%d").strftime("%d-%b-%Y") or expiries[0]
    rows = [
        StrikeRow(strike=float(d["strikePrice"]), call=_leg(d.get("CE")), put=_leg(d.get("PE")))
        for d in data if d.get("expiryDate") == want
    ]
    if not rows:
        raise ProviderError(f"expiry {want} not in NSE data: {expiries}")
    return ChainSnapshot(symbol=symbol, expiry=_expiry_iso(want), spot=num(rec.get("underlyingValue")),
                         source="nse", rows=rows)


class NSEPublic(Provider):
    name = "nse"

    def __init__(self, retries: int = 3):
        self.retries = retries

    def fetch_chain(self, symbol: str, expiry: Optional[str] = None) -> ChainSnapshot:
        import requests  # local import so other providers work without it

        symbol = symbol.upper()
        path = "/api/option-chain-" + ("indices" if symbol in INDICES else "equities")
        url = os.environ.get("NSE_CHAIN_URL", BASE + path)
        last = None
        for attempt in range(self.retries):
            try:
                s = requests.Session()
                s.headers.update(HEADERS)
                s.get(BASE + "/option-chain", timeout=10)      # cookie handshake
                r = s.get(url, params={"symbol": symbol}, timeout=15)
                r.raise_for_status()
                return parse_nse(r.json(), symbol, expiry)
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(1.5 * (attempt + 1))
        raise ProviderError(f"NSE fetch failed after {self.retries} tries: {last}")
