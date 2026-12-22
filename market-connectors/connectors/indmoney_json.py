"""Adapter: INDmoney MCP `get_indian_stocks_option_chain` JSON -> ChainSnapshot.

The INDmoney / NSE-bhavcopy / cm-market connectors exist only inside Claude (MCP), so they cannot be
called from a Python loop. This adapter lets a chain pulled in Claude be saved to a file and fed to the
same analytics/tracker. Note INDmoney's `oi_change` is a PERCENT, so it is converted to absolute here.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from .base import ChainSnapshot, Leg, StrikeRow, num


def _leg(d: Optional[dict]) -> Leg:
    if not d:
        return Leg()
    oi, pct = num(d.get("oi")), num(d.get("oi_change"))
    chg = None
    if oi is not None and pct is not None and pct > -100:
        chg = oi - oi / (1 + pct / 100)
    return Leg(ltp=num(d.get("current_price")), oi=oi, oi_change=chg, volume=num(d.get("volume")),
               iv=num(d.get("iv")) or None, bid=num(d.get("buy_price")), ask=num(d.get("sell_price")),
               delta=num(d.get("delta")))


def from_indmoney(payload: dict, symbol: str = "NIFTY") -> ChainSnapshot:
    ent = payload.get("entity_details", {})
    exp = str(payload.get("selected_expiry", ""))
    exp_iso = datetime.strptime(exp, "%Y%m%d").strftime("%Y-%m-%d") if len(exp) == 8 else exp
    rows = [StrikeRow(strike=float(r["strike_price"]), call=_leg(r.get("call_data")), put=_leg(r.get("put_data")))
            for r in payload.get("option_chain_data", [])]
    return ChainSnapshot(symbol=symbol, expiry=exp_iso, spot=num(ent.get("live_price")), source="indmoney",
                         ts=payload.get("retrieved_at_ist") or ChainSnapshot(symbol, exp_iso, None, "").ts, rows=rows)
