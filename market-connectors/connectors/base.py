"""Common data model + provider interface. Read-only: nothing here can place orders."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import Optional

IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class Leg:
    ltp: Optional[float] = None
    oi: Optional[float] = None          # contracts (shares), not lots
    oi_change: Optional[float] = None   # absolute change vs previous close; None if provider has none
    volume: Optional[float] = None
    iv: Optional[float] = None          # percent
    bid: Optional[float] = None
    ask: Optional[float] = None
    delta: Optional[float] = None


@dataclass
class StrikeRow:
    strike: float
    call: Leg = field(default_factory=Leg)
    put: Leg = field(default_factory=Leg)


@dataclass
class ChainSnapshot:
    symbol: str
    expiry: str                  # YYYY-MM-DD
    spot: Optional[float]
    source: str
    ts: str = field(default_factory=now_ist)
    rows: list[StrikeRow] = field(default_factory=list)

    def sorted_rows(self) -> list[StrikeRow]:
        return sorted(self.rows, key=lambda r: r.strike)


class ProviderError(RuntimeError):
    pass


class ProviderUnavailable(ProviderError):
    """Missing credentials / library, so the provider should be skipped, not retried."""


class Provider(ABC):
    name = "base"

    @abstractmethod
    def fetch_chain(self, symbol: str, expiry: Optional[str] = None) -> ChainSnapshot:
        """Return a normalized option chain. expiry=None means the nearest expiry."""

    def fetch_spot(self, symbol: str) -> Optional[float]:
        return self.fetch_chain(symbol).spot


def num(x) -> Optional[float]:
    try:
        if x is None or x == "" or x == "-":
            return None
        return float(x)
    except (TypeError, ValueError):
        return None
