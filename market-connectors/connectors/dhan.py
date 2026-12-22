"""Dhan official Data API option chain (REST). Read-only.

Needs env: DHAN_CLIENT_ID, DHAN_ACCESS_TOKEN (Data API subscription required).
NOT verified against the live API from this build environment: check field names
once with a real call (python -m connectors.dhan NIFTY) before relying on it.
"""
from __future__ import annotations

import os
from typing import Optional

from .base import ChainSnapshot, Leg, Provider, ProviderError, ProviderUnavailable, StrikeRow, num

API = "https://api.dhan.co/v2"
# Underlying security ids for index options (segment IDX_I)
UNDERLYING = {"NIFTY": 13, "BANKNIFTY": 25, "FINNIFTY": 27, "MIDCPNIFTY": 442, "SENSEX": 51}


def _leg(d: Optional[dict]) -> Leg:
    if not d:
        return Leg()
    prev = num(d.get("previous_oi"))
    oi = num(d.get("oi"))
    g = d.get("greeks") or {}
    return Leg(
        ltp=num(d.get("last_price")), oi=oi,
        oi_change=(oi - prev) if (oi is not None and prev is not None) else None,
        volume=num(d.get("volume")), iv=num(d.get("implied_volatility")),
        bid=num(d.get("top_bid_price")), ask=num(d.get("top_ask_price")), delta=num(g.get("delta")),
    )


def parse_dhan(payload: dict, symbol: str, expiry: str) -> ChainSnapshot:
    d = payload.get("data") or {}
    oc = d.get("oc") or {}
    if not oc:
        raise ProviderError(f"Dhan returned no chain: {str(payload)[:200]}")
    rows = [StrikeRow(strike=float(k), call=_leg(v.get("ce")), put=_leg(v.get("pe"))) for k, v in oc.items()]
    return ChainSnapshot(symbol=symbol, expiry=expiry, spot=num(d.get("last_price")), source="dhan", rows=rows)


class Dhan(Provider):
    name = "dhan"

    def __init__(self):
        self.client_id = os.environ.get("DHAN_CLIENT_ID")
        self.token = os.environ.get("DHAN_ACCESS_TOKEN")
        if not (self.client_id and self.token):
            raise ProviderUnavailable("set DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN")

    def _post(self, path: str, body: dict) -> dict:
        import requests
        r = requests.post(API + path, json=body, timeout=15, headers={
            "access-token": self.token, "client-id": self.client_id,
            "Content-Type": "application/json", "Accept": "application/json"})
        if r.status_code != 200:
            raise ProviderError(f"Dhan {path} -> {r.status_code}: {r.text[:200]}")
        return r.json()

    def fetch_chain(self, symbol: str, expiry: Optional[str] = None) -> ChainSnapshot:
        symbol = symbol.upper()
        if symbol not in UNDERLYING:
            raise ProviderError(f"{symbol}: add its Dhan security id to UNDERLYING")
        scrip = {"UnderlyingScrip": UNDERLYING[symbol], "UnderlyingSeg": "IDX_I"}
        if not expiry:
            expiry = sorted(self._post("/optionchain/expirylist", scrip).get("data", []))[0]
        return parse_dhan(self._post("/optionchain", {**scrip, "Expiry": expiry}), symbol, expiry)


if __name__ == "__main__":
    import sys
    snap = Dhan().fetch_chain(sys.argv[1] if len(sys.argv) > 1 else "NIFTY")
    print(snap.symbol, snap.expiry, snap.spot, len(snap.rows), "strikes")
