---
name: "india-scanner"
description: 'Chart Scanner for Indian markets. Finds today''s setups across NSE stocks, Nifty, Bank Nifty, Sensex and MCX: 20-day breakouts/breakdowns on volume, NR7, inside days, narrow CPR, 3-day trends, RSI stretch, opening-range breaks so far today, and an option-chain read (PCR, call wall, put wall, max pain, ATM straddle, OI build-up per strike) and a volatility read (IV solved from premiums, IV vs HV20, put skew, the move priced in). Writes trader/watchlist.json for india-news and india-entry. Use when the user says "scan the market", "find setups", "which stocks are trending today", "what is breaking out", "best option setup today", "OI analysis", "where is support and resistance", "build my watchlist", "is IV high", "are options cheap", "IV vs HV", "expected move", or at the start of the trading day.'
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
python3 "${CLAUDE_SKILL_DIR}/scan.py" vol --chain trader/chains/NIFTY.json --daily trader/candles/daily/NIFTY.json --write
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
   See "INDmoney call rules" below: the expiry arguments are easy to get wrong.
5. **Global cues** before 9:15: GIFT Nifty, US close, Asia, crude, dollar/rupee, FII/DII
   (web search). Say each source and its time.

## INDmoney call rules (read before the first call)

These come from a real failure: a call to `get_indian_stocks_option_chain` was rejected
with "could not be parsed as JSON" because the arguments were
`{"ind_key": "INDS33701", "use_expiry_date": 2026-12-29, "strikes_around_atm": 4}`.
Two mistakes caused it, and the same call was then repeated unchanged three times.

1. **`use_expiry_date` is a boolean, never a date.** It only says whether you are choosing an
   expiry. The date itself goes in a separate `expiry_date` argument, as a quoted string.
   - Nearest expiry: `use_expiry_date: false` and no `expiry_date`.
   - A chosen expiry: `use_expiry_date: true` and `expiry_date: "2026-12-29"`
     (YYYY-MM-DD or YYYYMMDD, quoted).
   - Correct example:
     `{"ind_key": "INDS33701", "use_expiry_date": true, "expiry_date": "2026-12-29", "strikes_around_atm": 4}`
2. **Every date is a quoted string.** `2026-12-29` without quotes is not valid JSON (it is
   neither a string nor a number). Also quote every `ind_key`.
3. **`expiry_date` must be an expiry the instrument really has.** If unsure, call once with
   `use_expiry_date: false`, read `expiry_list` in the result, then call again with one of
   those values. A date that is not on the list is rejected.
4. **If the tool's schema is not loaded, load it first.** When a tool shows up only as a name
   (deferred), or your call comes back wrapped as `__unparsedToolInput`, do not guess the
   arguments. Run ToolSearch with `select:<tool_name>`, read the parameter types, then call.
5. **Never repeat a failed call unchanged.** A validation error names the problem. Fix the
   argument it points at (type, quoting, missing field) or reload the schema, then retry once.
   If the second try fails, say so plainly instead of looping.
6. **Other argument rules seen in practice:**
   - `get_indian_stocks_ohlc` needs both `interval` and `lookback`.
   - `get_indian_stocks_details` takes at most 10 `ind_keys` per call.
   - `lookup_ind_keys` takes `names` (up to 10), plus an optional `filter_type`
     (`IN_STOCKS`, `IN_STOCKS_FNO`, `IN_COMMODITY`).
   - `get_indian_stocks_movers` needs a category such as `top-gainers`.
   - MCX option chains carry no greeks. For one contract's greeks use `get_indian_stocks_details`.

## Reading the results

- Score = how many independent things line up. Bias CE/PE is the chart's lean, not a call.
- OI: the biggest call OI strike is resistance writers defend; the biggest put OI is support.
  The ATM straddle is the move priced in by expiry. Fresh writing (OI up, price down) matters
  more than the total.
- OI build-up (price change vs OI change, per strike): PE short build-up = writers defend
  below (support, bullish); CE short build-up = writers defend above (bearish); CE short
  covering = call writers running (bullish); PE short covering = bearish. The tool tags
  strikes even where INDmoney sends no tag.
- Volatility (`vol`). INDmoney sends `iv: 0`, so IV is solved from each premium (Black-76 on
  the put-call-parity forward; its deltas match INDmoney's). Read it as an option BUYER:
  - IV/HV20 under 0.9: options are cheap against recent movement, buying has the wind behind it.
  - 0.9-1.25: fair. Over 1.25: expensive; prefer ITM, smaller size, or skip, and expect IV to
    drop after results, RBI or expiry (IV crush).
  - Put skew > +0.5 pt: puts dearer, the market fears a fall. Calls dearer: upside chase.
  - The 1-sigma move "for the rest of today" is what the market prices; a target beyond it
    needs luck. Theta is charged every calendar day, weekends included.
- Prefer names with a reason (news, results, sector move, deal) on top of the chart: check
  with india-news.
- Index expiries (2026): Nifty weekly on Tuesday, Sensex weekly on Thursday, Bank Nifty
  and the rest monthly (last Tuesday). Lots: Nifty 65, Bank Nifty 30, Sensex 20.

## Output

A ranked shortlist (top 3-5), each with the setup, the side, the level that confirms it,
the level that kills it, the option liquidity, and for indices the IV/HV verdict and today's
priced move. Then: "Next: /india-news, then /india-entry."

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
