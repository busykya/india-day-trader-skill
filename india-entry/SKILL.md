---
name: india-entry
description: >-
  Entry Timer for Indian intraday option buying. Watches 5-minute bars and
  calls the entry on the first completed bar after the opening range that
  closes beyond the range AND on the right side of VWAP AND outside the CPR
  band (ORB + VWAP + CPR confluence), or beyond a level you give. Says
  waiting (and what it needs), triggered (CE or PE, time, price), expired,
  range forming, or not open yet; tightens the entry cut-off on an index
  expiry day. Writes trader/entry.json for india-exit. Use when the user
  says "tell me when to enter", "has Nifty broken out", "is it a CE or PE",
  "ORB", "VWAP", "CPR", "time my entry", "watch Sensex", or after
  india-scanner and india-news.
argument-hint: "[symbol] [level]"
---

# india-entry

`${CLAUDE_SKILL_DIR}` is this skill's folder.

```bash
python3 "${CLAUDE_SKILL_DIR}/entry.py" check NIFTY --input trader/candles/5m/NIFTY.json --write
python3 "${CLAUDE_SKILL_DIR}/entry.py" check SENSEX --input s.json --or-minutes 15 --write
python3 "${CLAUDE_SKILL_DIR}/entry.py" check HCLTECH --input h.json --level 1605 --direction up --write
python3 "${CLAUDE_SKILL_DIR}/entry.py" check CRUDEOIL --input crude.json --prev 7737,7585,7629
```

`--now "2026-12-10 10:20"` pins the IST clock. Exit code 0 = triggered.

## Data

INDmoney `get_indian_stocks_ohlc` (interval 5minute, lookback 7d: it must include
yesterday for the CPR) saved to a file. For MCX use the futures key from
`lookup_ind_keys(filter_type="IN_COMMODITY")`; MCX bars start at 09:00, so pass
`--prev H,L,C` of the last full day if the file starts mid-session. The Dhan
connector's intraday candles work too. Yahoo is used only when no --input is given.

## The rule

1. Opening range = first 15 minutes (09:15-09:30 NSE/BSE). Nothing before it completes.
2. CE when a completed 5-minute bar closes above the range high, above VWAP, above the CPR top.
   PE when it closes below the range low, below VWAP, below the CPR bottom.
3. Entries close at 14:30 (13:30 on that index's expiry day). After that: expired.
4. A narrow CPR (< 0.1% wide) means a trending day is more likely; a wide one means range.
5. Indices have no volume: VWAP is then an equal-weight average of the typical price. Say so.
   For a stock or futures, VWAP is the real volume-weighted one.

## Steps

1. Get fresh bars, run `check`, report the state in one line plus the levels.
2. Waiting: say exactly what close it needs and offer a re-check (a scheduled task every
   5 minutes during market hours works; each run re-fetches the bars).
3. Triggered: hand over to /india-exit. Expired: no trade today on this setup. Say it plainly.

## What it never does

Never places an order, never calls a trigger on a bar that has not closed, never treats
a delayed bar as live.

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
