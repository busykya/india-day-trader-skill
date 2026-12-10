---
name: india-scanner
description: >-
  Chart Scanner for Indian markets. Finds today's setups across NSE stocks,
  Nifty, Bank Nifty, Sensex and MCX: 20-day breakouts/breakdowns on volume,
  NR7, inside days, narrow CPR, 3-day trends, RSI stretch, opening-range
  breaks so far today, and an option-chain read (PCR, call wall, put wall,
  max pain, ATM straddle). Writes trader/watchlist.json for india-news and
  india-entry. Use when the user says "scan the market", "find setups",
  "which stocks are trending today", "what is breaking out", "best option
  setup today", "OI analysis", "where is support and resistance", "build my
  watchlist", or at the start of the trading day.
argument-hint: "[symbols or index]"
---

# india-scanner

Finds what deserves attention today, and says which side (CE or PE) the
chart leans to. A scan is a shortlist, never a trade.

`${CLAUDE_SKILL_DIR}` is this skill's folder.

```bash
python3 "${CLAUDE_SKILL_DIR}/scan.py" daily --dir trader/candles/daily --write   # one file per symbol
python3 "${CLAUDE_SKILL_DIR}/scan.py" daily --symbols RELIANCE,HCLTECH,ETERNAL     # Yahoo .NS, if reachable
python3 "${CLAUDE_SKILL_DIR}/scan.py" orb --dir trader/candles/5m --at 10:15
python3 "${CLAUDE_SKILL_DIR}/scan.py" oi --chain trader/chains/NIFTY.json --chain trader/chains/SENSEX.json
```

## Getting the data (connectors first)

The scripts read files, so they work even where the internet is blocked.
Prefer the user's connected tools and save each tool result as-is (JSON) to a file:

1. **Universe.** Start from what moved yesterday: nse-bhavcopy `get_top_by_volume`
   (sortBy value, n 25-50) and `get_top_movers` (gain and loss), plus
   `get_index_movers` for sector rotation. Keep F&O names (they have options).
   Add the user's own list from `trader/universe.txt` if it exists.
2. **Daily candles.** For each name, INDmoney `lookup_ind_keys` then
   `get_indian_stocks_ohlc` (interval 1day, lookback 1y) -> `trader/candles/daily/<SYMBOL>.json`.
   nse-bhavcopy `get_stock_history` works too (save its rows).
3. **Intraday.** `get_indian_stocks_ohlc` (5minute, lookback 1d or 7d) -> `trader/candles/5m/<SYMBOL>.json`.
4. **Option chains.** INDmoney `get_indian_stocks_option_chain` (strikes_around_atm 10) for
   NIFTY 50 (INDI00012), BANK NIFTY (INDI00024), SENSEX (INDI00050), F&O stocks, and MCX
   futures keys from `lookup_ind_keys(filter_type="IN_COMMODITY")` -> `trader/chains/<NAME>.json`.
   The Dhan connector's option chain (with Greeks) is a fine alternative.
5. **Global cues** before 9:15: GIFT Nifty, US close, Asia, crude, dollar/rupee, FII/DII
   (web search). Say each source and its time.

## Reading the results

- Score = how many independent things line up. Bias CE/PE is the chart's lean, not a call.
- OI: the biggest call OI strike is resistance writers defend; the biggest put OI is support.
  The ATM straddle is the move priced in by expiry. Fresh writing (OI up, price down) matters
  more than the total.
- Prefer names with a reason (news, results, sector move, deal) on top of the chart: check
  with india-news.
- Index expiries (2026): Nifty weekly on Tuesday, Sensex weekly on Thursday, Bank Nifty
  and the rest monthly (last Tuesday). Lots: Nifty 65, Bank Nifty 30, Sensex 20.

## Output

A ranked shortlist (top 3-5), each with the setup, the side, the level that confirms it,
the level that kills it, and the option liquidity. Then: "Next: /india-news, then /india-entry."

## What it never does

Never calls a stock a buy or a sell, never places an order, never presents delayed data as live.

## Safety

- Education and tooling, not investment advice. SEBI's own study found that over nine in ten
  individual F&O traders lose money. Only trade money you can afford to lose.
- Option BUYING only by default. Option selling (writing) is blocked unless the user sets
  `"allow_option_selling": true` in trader/config.json themselves.
- Paper trading by default (`"paper": true`, `"broker": "paper"`). Going live is the user's own decision.
- Nothing in this pack places an order except india-broker, and only when all three hold:
  india-risk passed that exact order today, the user typed an explicit yes for that one order
  in the chat, and the user clicked Allow once on Claude's own card because the broker's order
  tools are set to "Needs approval" (Customize > Connectors > tool permissions). Never set an
  order tool to "Always allow". Never place orders from a scheduled or background task.
- Never ask for, read, store or repeat API keys, access tokens, passwords or OTPs. Broker sign-in
  happens in the connector's own screen.
- All times are IST. Free/delayed data is not a live feed: check the broker's price before acting.
