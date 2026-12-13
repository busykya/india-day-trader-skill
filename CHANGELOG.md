# Changelog

## 1.1.0 - 2026-12-13

- **Option math in the shared engine** (`common/india_market.py`): Black-76 price and greeks,
  implied volatility solved from the premium (INDmoney sends `iv: 0`), the put-call-parity
  forward, HV20, IV/HV verdict for buyers, the 1-sigma move priced for the rest of the day /
  one session / to expiry, and price-vs-OI build-up tags with what each means for the underlying.
- **india-scanner**: new `vol` command (ATM IV, put skew, priced move, HV20, IV/HV, IV and greeks
  per strike, `--write` to trader/vol.json). `oi` now tags build-up on every strike.
- **india-exit**: volatility line and CHECK warnings: target in sigmas with touch odds, theta per
  day as % of premium, overpriced strikes. MCX chains get computed greeks instead of assumed ones.
- Tests for IV round trip, put-call parity, build-up tags, `vol` and the exit check (15 pass).
- Ideas adapted from the MIT-licensed Vikalp options lab (github.com/biranjan01/vikalp).

## 1.0.0 - 2026-12-10

- First release: 11 skills.
