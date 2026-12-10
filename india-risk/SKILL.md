---
name: india-risk
description: >-
  Risk Manager for Indian F&O trading. Checks every proposed order against
  your limits and BLOCKS anything over them before it can reach a broker:
  stop and target present, option buying only, loss at stop incl. charges vs
  max loss per trade, daily loss limit, trades per day, stop after N losses
  in a row, entry window (tighter on Nifty Tuesday / Sensex Thursday expiry),
  market open and NSE/MCX holidays, lot multiple, freeze quantity, minimum
  premium, bid-ask spread, outlay and cash, reward:risk, blocked symbols,
  F&O ban list, event days (RBI, Budget, results) and duplicates. Exits are
  never blocked by a day limit. Prints PASS or BLOCK with the reason. Use
  when the user says "check my order", "can I take this trade", "is this
  safe", "risk check", "how much have I lost today", and always before
  india-broker.
argument-hint: ""
---

# india-risk

`${CLAUDE_SKILL_DIR}` is this skill's folder.

```bash
python3 "${CLAUDE_SKILL_DIR}/check.py"                    # trader/orders.json
python3 "${CLAUDE_SKILL_DIR}/check.py" --cash 80000 --json
```

## What it reads

| file | what |
| --- | --- |
| trader/orders.json | the proposed order(s) from india-budget or `ticket.py flatten` |
| trader/config.json | the limits (see india-budget's config.example.json) |
| trader/state/broker.json | today's trades and P&L, for the daily limits |
| trader/portfolio.json | cash and open positions |
| trader/fo_ban.json | optional `{"2026-12-10": ["SYMBOL", ...]}` from NSE's F&O ban list |

It writes trader/state/risk.json; india-broker only shows an order that PASSed today.

## Steps

1. Refresh what you can: funds and positions from the broker connector, today's F&O ban list
   (NSE "Securities in ban period", web search), event days into config `"events"`.
2. Run it. PASS: hand to /india-broker. BLOCK: read each reason to the user plainly. Never
   edit the limits to make an order pass; only the user changes their own rules.

## What it never does

Never overrides a BLOCK, never places an order, never lets an entry through after the daily
loss limit is hit.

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
