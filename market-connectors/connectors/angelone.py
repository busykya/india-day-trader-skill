"""Angel One SmartAPI option chain via scrip master + REST quote (FULL mode). Read-only.

Needs env: ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PIN, ANGEL_TOTP_SECRET
(secrets come from env vars, never from spreadsheet cells), and `pip install smartapi-python pyotp`.
Angel's quote API gives OI but not OI change, so oi_change is filled by the tracker from the previous snapshot.
NOT verified live from this build environment.
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Optional

from .base import ChainSnapshot, Leg, Provider, ProviderError, ProviderUnavailable, StrikeRow, num

SCRIP_MASTER = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
QUOTE_URL = "https://apiconnect.angelone.in/rest/secure/angelbroking/market/v1/quote/"
SPOT_TOKEN = {"NIFTY": ("NSE", "99926000"), "BANKNIFTY": ("NSE", "99926009"),
              "FINNIFTY": ("NSE", "99926037"), "SENSEX": ("BSE", "99919000")}


class AngelOne(Provider):
    name = "angelone"

    def __init__(self):
        env = {k: os.environ.get(k) for k in
               ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_TOTP_SECRET")}
        if not all(env.values()):
            raise ProviderUnavailable("set ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PIN, ANGEL_TOTP_SECRET")
        try:
            import pyotp
            from SmartApi import SmartConnect
        except ImportError as e:
            raise ProviderUnavailable(f"pip install smartapi-python pyotp ({e})")
        self.api_key = env["ANGEL_API_KEY"]
        obj = SmartConnect(api_key=self.api_key)
        sess = obj.generateSession(env["ANGEL_CLIENT_CODE"], env["ANGEL_PIN"], pyotp.TOTP(env["ANGEL_TOTP_SECRET"]).now())
        if not sess or not sess.get("status"):
            raise ProviderError(f"Angel login failed: {sess and sess.get('message')}")
        self.jwt = sess["data"]["jwtToken"]
        self._master = None

    def _headers(self):
        return {"X-PrivateKey": self.api_key, "Authorization": self.jwt, "Accept": "application/json",
                "Content-Type": "application/json", "X-UserType": "USER", "X-SourceID": "WEB",
                "X-ClientLocalIP": "127.0.0.1", "X-ClientPublicIP": "127.0.0.1", "X-MACAddress": "00:00:00:00:00:00"}

    def _quote(self, exchange: str, tokens: list[str]) -> list[dict]:
        import requests
        out = []
        for i in range(0, len(tokens), 50):                       # API limit: 50 tokens per call
            r = requests.post(QUOTE_URL, headers=self._headers(), timeout=15,
                              json={"mode": "FULL", "exchangeTokens": {exchange: tokens[i:i + 50]}})
            j = r.json()
            if not j.get("status"):
                raise ProviderError(f"Angel quote failed: {str(j)[:200]}")
            out += j["data"]["fetched"]
        return out

    def _instruments(self, symbol: str):
        import requests
        if self._master is None:
            self._master = requests.get(SCRIP_MASTER, timeout=60).json()
        return [m for m in self._master if m.get("name") == symbol and m.get("instrumenttype") == "OPTIDX"]

    def fetch_chain(self, symbol: str, expiry: Optional[str] = None, strikes_each_side: int = 12) -> ChainSnapshot:
        symbol = symbol.upper()
        if symbol not in SPOT_TOKEN:
            raise ProviderError(f"{symbol}: add its spot token to SPOT_TOKEN")
        ex, tok = SPOT_TOKEN[symbol]
        spot = num(self._quote(ex, [tok])[0].get("ltp"))
        ins = self._instruments(symbol)
        for m in ins:
            m["_exp"] = datetime.strptime(m["expiry"], "%d%b%Y").date()
        today = datetime.now().date()
        exps = sorted({m["_exp"] for m in ins if m["_exp"] >= today})
        exp = datetime.strptime(expiry, "%Y-%m-%d").date() if expiry else exps[0]
        step = 50 if symbol != "BANKNIFTY" else 100
        atm = round(spot / step) * step
        want = {atm + i * step for i in range(-strikes_each_side, strikes_each_side + 1)}
        sel = [m for m in ins if m["_exp"] == exp and float(m["strike"]) / 100 in want]   # strike stored x100
        quotes = {q["symbolToken"]: q for q in self._quote("NFO" if symbol != "SENSEX" else "BFO", [m["token"] for m in sel])}
        rows: dict[float, StrikeRow] = {}
        for m in sel:
            q = quotes.get(m["token"])
            if not q:
                continue
            k = float(m["strike"]) / 100
            leg = Leg(ltp=num(q.get("ltp")), oi=num(q.get("opnInterest")), volume=num(q.get("tradeVolume")),
                      bid=num((q.get("depth", {}).get("buy") or [{}])[0].get("price")),
                      ask=num((q.get("depth", {}).get("sell") or [{}])[0].get("price")))
            row = rows.setdefault(k, StrikeRow(strike=k))
            if m["symbol"].endswith("CE"):
                row.call = leg
            else:
                row.put = leg
        if not rows:
            raise ProviderError("Angel returned no option quotes")
        return ChainSnapshot(symbol=symbol, expiry=exp.isoformat(), spot=spot, source="angelone", rows=list(rows.values()))
