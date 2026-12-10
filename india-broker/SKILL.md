---
name: india-broker
description: >-
  Order Executor for Indian brokers: Dhan (official Dhan MCP), IIFL (through
  Quantplay's MCP) and paper trading (default). Shows each approved order as
  a plain ticket plus the exact payload (Dhan super order with target and
  stop-loss legs), records the user's yes word for word, then Claude's own
  Allow once / Deny card asks again. Builds the exit ticket by the flat-by
  time, records fills and closes, and keeps the log india-risk uses for the
  daily limits. INDmoney is read-only (prices, holdings), never orders. Use
  when the user says "place the order", "buy it", "execute", "send to Dhan",
  "connect Dhan", "connect IIFL", "close my position", "exit", "square off",
  or after india-risk passes.
argument-hint: "[order number]"
---

# india-broker

The only skill that can lead to a real order, so the strictest. Three gates, every order:

1. **india-risk passed this exact order today** (fingerprint match).
2. **The user typed an explicit yes for this one order** in the chat.
3. **The user clicked Allow once** on Claude's card (order tools set to "Needs approval").

`${CLAUDE_SKILL_DIR}` is this skill's folder.

```bash
python3 "${CLAUDE_SKILL_DIR}/ticket.py" show
python3 "${CLAUDE_SKILL_DIR}/ticket.py" approve --index 1 --reply "<the user's reply, word for word>"
python3 "${CLAUDE_SKILL_DIR}/ticket.py" result --index 1 --status placed --broker-id <id> --fill 218.0
python3 "${CLAUDE_SKILL_DIR}/ticket.py" paper --index 1 --fill 218.0
python3 "${CLAUDE_SKILL_DIR}/ticket.py" close --slug <option slug> --qty 65 --price 230 --reason target
python3 "${CLAUDE_SKILL_DIR}/ticket.py" flatten --slug <option slug> --qty 65
python3 "${CLAUDE_SKILL_DIR}/ticket.py" log
```

## Setup A: Dhan (official MCP)

Dhan runs its own MCP server (docs.dhanhq.co/mcp): live quotes, option chain with Greeks,
funds, positions, margin, alerts, and orders including super orders (entry + target +
stop-loss). The user connects it in Claude (Customize > Connectors > Add custom connector,
using the URL in Dhan's MCP docs) and signs in on Dhan's own screen; Dhan asks for consent
per session. Then, in the connector's tool permissions:
- every tool that places, modifies, cancels or converts an order: **Needs approval**. Never Always allow.
- read-only tools (quotes, chain, funds, positions, order book): Always allow is fine.
Set `"broker": "dhan"` in trader/config.json. The ticket's `securityId` is a placeholder:
look it up with the Dhan connector's instrument/option-chain tool for the exact strike and expiry.

## Setup B: IIFL through Quantplay

IIFL has no first-party Claude connector. Quantplay hosts an MCP for IIFL XTS
(quantplay.tech/brokers/iifl): the user creates IIFL XTS API keys, adds the IIFL account in
Quantplay, then adds Quantplay's MCP URL as a custom connector. Reading is free; placing
orders needs their PRO plan and ticking "Place, modify and cancel orders" on the approval
screen. Set its order tools to Needs approval. Set `"broker": "iifl"`.

## INDmoney

INDmoney's MCP (mcp.indmoney.com/mcp) is read-only by design: use it for prices, option
chains, candles and holdings. It cannot place orders. Place INDmoney trades in its app.

## Steps: the entry

1. `ticket.py show`. Only READY tickets go to the user.
2. Show ONE ticket and ask: "Place this order? Reply yes or no." One order per question; never "yes to all".
3. `ticket.py approve --index N --reply "<reply word for word>"`. "Not recorded" means it was not
   an explicit yes for that order: ask again, never turn a reply into a yes yourself.
4. Paper: `ticket.py paper --index N --fill <LTP>`. Live: call the broker's order tool with exactly the
   ticket's payload; Claude's card appears; then `ticket.py result` with the order id and fill.
5. A failed order is not retried without a new risk check and a new yes.

## Steps: the exit

- Super order / SL at the broker filled: check positions, then `ticket.py close ... --reason stop|target`.
- By the flat-by time anything open is closed: read the position, `ticket.py flatten`, cancel the
  super order's pending legs (Needs approval), /india-risk, the user's yes, then place the sell.
- Brokers square off intraday (INTRADAY/MIS) positions themselves near the close and charge for it.

## What it never does

- Never places an order without all three gates, or two orders on one yes.
- Never places orders from a scheduled or background task: nobody is there to say yes.
- Never asks for, reads or repeats API keys, tokens, passwords or OTPs.
- Never switches paper to live; the user does that in their own config.
- Never sells options to open (writing) unless the user's config allows it and they confirm.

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
