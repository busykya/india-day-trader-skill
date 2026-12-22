"""Chain analytics. Pure functions on ChainSnapshot; no network."""
from __future__ import annotations

from connectors.base import ChainSnapshot


def _oi(leg):
    return leg.oi or 0.0


def pcr_oi(s: ChainSnapshot) -> float | None:
    c = sum(_oi(r.call) for r in s.rows)
    p = sum(_oi(r.put) for r in s.rows)
    return round(p / c, 3) if c else None


def max_pain(s: ChainSnapshot) -> float | None:
    rows = s.sorted_rows()
    if not rows:
        return None
    best, best_loss = None, float("inf")
    for k in (r.strike for r in rows):
        loss = sum(_oi(r.call) * max(k - r.strike, 0) + _oi(r.put) * max(r.strike - k, 0) for r in rows)
        if loss < best_loss:
            best, best_loss = k, loss
    return best


def walls(s: ChainSnapshot, n: int = 3) -> dict:
    top = lambda side: [(r.strike, getattr(r, side).oi) for r in
                        sorted(s.rows, key=lambda r: _oi(getattr(r, side)), reverse=True)[:n]]
    return {"call_walls": top("call"), "put_walls": top("put")}


def atm_straddle(s: ChainSnapshot) -> dict | None:
    if s.spot is None or not s.rows:
        return None
    r = min(s.rows, key=lambda r: abs(r.strike - s.spot))
    if r.call.ltp is None or r.put.ltp is None:
        return None
    prem = r.call.ltp + r.put.ltp
    return {"atm": r.strike, "premium": round(prem, 2),
            "range": (round(s.spot - prem, 1), round(s.spot + prem, 1))}


def oi_delta(prev: ChainSnapshot, cur: ChainSnapshot) -> list[dict]:
    """Per-strike OI change between two snapshots of the same expiry (what Angel's feed lacks)."""
    p = {r.strike: r for r in prev.rows}
    out = []
    for r in cur.sorted_rows():
        q = p.get(r.strike)
        if q:
            out.append({"strike": r.strike,
                        "call_oi_chg": _oi(r.call) - _oi(q.call),
                        "put_oi_chg": _oi(r.put) - _oi(q.put)})
    return out


def summary(s: ChainSnapshot) -> dict:
    return {"symbol": s.symbol, "expiry": s.expiry, "spot": s.spot, "source": s.source, "ts": s.ts,
            "pcr": pcr_oi(s), "max_pain": max_pain(s), **walls(s), "straddle": atm_straddle(s)}
