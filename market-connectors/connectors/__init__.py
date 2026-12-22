"""Provider registry with fallback. Providers missing credentials are skipped, not fatal."""
from __future__ import annotations

from typing import Optional

from .base import ChainSnapshot, ProviderError, ProviderUnavailable


def _make(name: str):
    if name == "dhan":
        from .dhan import Dhan
        return Dhan()
    if name == "angelone":
        from .angelone import AngelOne
        return AngelOne()
    if name == "nse":
        from .nse_public import NSEPublic
        return NSEPublic()
    raise ValueError(f"unknown provider {name!r}")


def fetch_chain(symbol: str, expiry: Optional[str] = None, order=("dhan", "angelone", "nse")) -> ChainSnapshot:
    """Try providers in order; return the first success. Raises with every reason if all fail."""
    errors = []
    for name in order:
        try:
            return _make(name).fetch_chain(symbol, expiry)
        except ProviderUnavailable as e:
            errors.append(f"{name}: skipped ({e})")
        except ProviderError as e:
            errors.append(f"{name}: failed ({e})")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: error ({type(e).__name__}: {e})")
    raise ProviderError("all providers failed:\n  " + "\n  ".join(errors))
