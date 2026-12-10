---
name: india-alerts
description: >-
  Price Alerts for Indian markets. Rings once when an index, stock, MCX
  future or an option premium crosses your level, when the stop or target
  of the plan hits, at your flat-by time, or at the opening bell. Knows NSE
  and BSE hours (09:15-15:30), MCX (09:00-23:30, 23:55 in US winter time),
  2026 NSE holidays, and which index expires today. Use when the user says
  "alert me when", "tell me if Nifty crosses", "watch my stop", "remind me
  to exit by 3:15", "is the market open", "when does MCX close", "which
  expiry is today", or right after india-exit writes a plan.
argument-hint: "[symbol] [price]"
---

# india-alerts

`${CLAUDE_SKILL_DIR}` is this skill's folder.

```bash
python3 "${CLAUDE_SKILL_DIR}/alerts.py" clock
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --from-plan
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --symbol NIFTY --above 26050 --today-only
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --symbol NATURALGAS --above 346 --label "post-EIA breakout"
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --at 21:00 --exchange MCX --label "US gas storage report"
python3 "${CLAUDE_SKILL_DIR}/alerts.py" check --quotes trader/quotes.json
python3 "${CLAUDE_SKILL_DIR}/alerts.py" list
```

## Quotes

`check` needs prices. Build `trader/quotes.json` as `{"NIFTY": 26012.5, "<option slug>": 221.4}`
from the INDmoney connector (`get_indian_stocks_details`, or the option chain's current_price for
the plan's strike) or the Dhan connector's quote tool, then run `check`. NSE/BSE names fall back
to Yahoo when reachable. MCX needs a connector quote.

## Steps

1. After india-exit: `add --from-plan` (underlying stop, target, option premium stop, flat-by). Confirm each back.
2. While the trade is open: re-check every few minutes. A Claude scheduled task can do it during
   market hours; each run fetches quotes and runs `check`. Free quotes lag; a price can pass a
   level between checks.
3. Say what rang in one line. A stop/target alert means the broker's leg probably filled: check
   positions and record it with india-broker. "Flat by" means close what is still open: india-broker
   `flatten`, india-risk, then the user's yes. Never act for them.

## What it never does

Never places, changes or cancels an order, never claims a quote is live, never predicts a price.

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
