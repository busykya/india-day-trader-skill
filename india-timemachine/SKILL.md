---
name: india-timemachine
description: >-
  Time Machine for Indian intraday trades. Before you risk a rupee, replays
  the rest of the session thousands of times from the instrument's own
  5-minute bars at the same time of day (seeded, repeatable), re-runs the
  same ORB + VWAP + CPR rule on every past session, and converts outcomes to
  option P&L per lot after time decay. Prints target-first / stop-first /
  neither odds, average R, the history, and one honest verdict. Use when the
  user says "run the time machine", "what are the odds", "backtest this",
  "simulate", "monte carlo", "is this a coin flip", or after india-exit.
argument-hint: "[paths]"
---

# india-timemachine

`${CLAUDE_SKILL_DIR}` is this skill's folder.

```bash
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --input trader/candles/5m/NIFTY.json --write
python3 "${CLAUDE_SKILL_DIR}/timemachine.py" run --input n.json --paths 20000 --seed 7
```

## Data

As many past sessions of 5-minute bars as possible. INDmoney gives 7 days of minute
bars per call (call `get_indian_stocks_ohlc` 5minute/7d); the Dhan connector's intraday
history goes further back; Yahoo gives ~60 days of 5-minute bars when reachable. Under
10 past sessions the tool warns that the odds are rough: say that to the user.

## How to read it

- Target first vs stop first is the core number; "neither" means flat by the close.
- Average R below zero = this setup has lost on this instrument recently: skip or shrink.
- The option line already subtracts time decay; on expiry day it is the number that matters.
- It is a simulation of past behaviour: news, gaps, RBI/Fed days and expiry pinning are not
  in it. Say so every time.

## What it never does

Never presents the odds as a prediction, never changes the plan by itself.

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
