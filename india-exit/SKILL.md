---
name: "india-exit"
description: 'Exit Planner for Indian option buying. Sets the stop, the target, the strike and the time exit before the entry: stop on the underlying (opening-range midpoint, CPR, ATR, % or a price), target at an R multiple or a pivot level, picks the strike from the option chain (ATM, or ITM on an index expiry day to cut theta) and converts the levels into option premium stop and target with the chain''s delta and gamma; flat by 15:15 (15:00 on expiry day, 23:15 on MCX). Refuses a stop on the wrong side, a stop inside the noise, a premium stop over 40%, or an illiquid strike. Checks the target against the move the option market prices for the rest of the day (sigmas and touch odds) and theta per day. Writes trader/plan.json. Use when the user says "where is my stop", "which strike", "set stop and target", "plan the exit", "risk reward", or right after india-entry triggers.'
argument-hint: "[symbol] [CE|PE] [entry]"
---

# india-exit

`${CLAUDE_SKILL_DIR}` is this skill's folder.

```bash
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --chain trader/chains/NIFTY.json --write          # from trader/entry.json
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --symbol SENSEX --side PE --entry 84500 --stop 84580 --target 84180 --chain s.json --write
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --symbol HCLTECH --side CE --entry 1606 --stop atr:0.5 --atr 38 --target 2R --chain h.json --write
```

`--stop`: or-mid (default) | or-opposite | cpr | atr:0.5 | pct:0.3 | price.
`--target`: 1.5R (default) | 1R | 2R | price | r1 | s1 | r2 | s2.
`--strike`: ATM | ITM1 | OTM1 (on an index expiry day the default is ITM1).

## Data

The option chain from INDmoney `get_indian_stocks_option_chain` saved as-is, or the Dhan
connector's chain. MCX chains carry no Greeks: the tool then computes delta and gamma from the IV it solves
from the premium (and only assumes them by moneyness if no IV can be solved).

Calling the INDmoney chain tool (get this right the first time):
- `use_expiry_date` is a boolean, never a date. Nearest expiry: `use_expiry_date: false`.
  A chosen expiry: `use_expiry_date: true` plus `expiry_date: "2026-12-29"` (quoted string,
  YYYY-MM-DD or YYYYMMDD).
- Correct: `{"ind_key": "INDS33701", "use_expiry_date": true, "expiry_date": "2026-12-29", "strikes_around_atm": 4}`
- Wrong: `"use_expiry_date": 2026-12-29` (a date in a boolean field, and unquoted, so it is
  invalid JSON and the call is rejected with "could not be parsed as JSON").
- Quote every `ind_key` and every date. `expiry_date` must be on the chain's `expiry_list`;
  if unsure, call once with `use_expiry_date: false`, read `expiry_list`, then call again.
- If the tool's schema is not loaded (deferred tool, or the call is wrapped as
  `__unparsedToolInput`), load it with ToolSearch `select:<tool_name>` before calling.
- Never resend a failed call unchanged: fix the argument the error names, retry once, then
  report the failure plainly.

## Volatility check (warnings, never a block)

From the chain's premiums (Black-76, IV solved because INDmoney sends `iv: 0`):
the strike's IV vs ATM, the 1-sigma move priced for the rest of today, how many sigmas the
target needs and the odds of price even touching it, and theta per day as % of premium.
- Target over 1 sigma: say so and offer a nearer target (1R, or the call/put wall).
- Theta 10%+ of premium per day: flat by the flat-by time, never overnight.
- Strike IV far above ATM: you are overpaying; ATM or ITM is cheaper.

## Rules

- The stop lives on the underlying; the premium stop is its translation. Both go on the
  order (a Dhan super order carries target and stop-loss legs).
- Premium levels ignore time decay; on expiry day the premium bleeds fast, so the time exit matters.
- Prefer liquid strikes (tight bid-ask, big OI). Deep OTM "cheap" options mostly expire at zero.
- Results, RBI policy or a US data release inside the trade: say it. Gaps jump stops.

## Output

One block: underlying entry/stop/target and R:R, the strike and expiry, premium entry/stop/
target, risk and reward per lot, the volatility line, flat-by time, any CHECK and any PROBLEM. Then "Next: /india-timemachine".

## What it never does

Never moves a stop further away after entry, never places an order, never hides a problem.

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
