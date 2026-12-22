# india-market-connectors

Read-only option-chain connectors + tracker for Indian markets. No order code exists in this package.

| Provider | Source | Needs | Status |
|---|---|---|---|
| `dhan` | Dhan Data API (official) | `DHAN_CLIENT_ID`, `DHAN_ACCESS_TOKEN` | parser tested on synthetic data only, verify live |
| `angelone` | SmartAPI scrip master + quote | `ANGEL_API_KEY`, `ANGEL_CLIENT_CODE`, `ANGEL_PIN`, `ANGEL_TOTP_SECRET`, `pip install smartapi-python pyotp` | untested live |
| `nse` | NSE public site (unofficial) | nothing | parser tested on synthetic data; endpoint/bot-protection changes often, keep as last fallback |
| `yahoo_quotes` | Yahoo public chart endpoint (unofficial, delayed) | nothing | spot, VIX, USDINR, crude, US indices; parser tested on synthetic data |
| `yahoo_quotes` | Yahoo public chart endpoint (unofficial, delayed) | nothing | spot, India VIX, USDINR, crude, US indices; parser tested on synthetic data |
| `indmoney_json` | chain saved from Claude's INDmoney connector | a JSON file | tested on a real chain |

Secrets come from environment variables only (the Excel repo reads a login password and TOTP secret from sheet cells; avoid that).

```
python tests/test_offline.py                          # offline tests
python track.py NIFTY --once --provider nse           # one fetch, stored in snapshots.db, writes latest.json
python track.py NIFTY --every 180                     # loop during market hours; fallback dhan > angelone > nse
python track.py NIFTY --from-json chain.json          # analyse a chain saved from Claude
```

Run from the project root: snapshots go to `trader/state/snapshots.db` and the latest chain to `trader/chain_latest.json`, next to the skill pack's other `trader/` files. Both open directly in Excel (Power Query / ODBC) or any BI tool, so Excel/xlwings is optional and Windows is not required.

Analytics: PCR (OI), max pain, top-3 call/put OI walls, ATM straddle range, per-strike OI change between snapshots.

Not included on purpose: Sensibull private-WebSocket scraping (terms of use), order placement.
