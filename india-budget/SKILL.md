---
name: india-budget
description: >-
  Budget Manager for Indian option buying. Sizes every trade in whole lots so
  the loss at the premium stop plus charges (brokerage, STT 0.15% on the
  sell side from 1 Apr 2026, exchange charges, GST, stamp duty) fits your max
  loss per trade, inside your capital, premium-outlay cap, max lots and cash;
  says which limit decided it, and writes ONE proposed order to
  trader/orders.json with the payload shapes for Dhan (super order) and IIFL
  (via Quantplay). Refuses when even one lot is too much. Use when the user
  says "how many lots", "size this trade", "I have ₹1 lakh", "I only want to
  risk ₹1,500", "set my rules", or after india-timemachine.
argument-hint: "[capital] [max loss]"
---

# india-budget

`${CLAUDE_SKILL_DIR}` is this skill's folder.

```bash
python3 "${CLAUDE_SKILL_DIR}/size.py"                    # trader/plan.json + trader/config.json
python3 "${CLAUDE_SKILL_DIR}/size.py" --write
python3 "${CLAUDE_SKILL_DIR}/size.py" --capital 100000 --max-loss 1500 --cash 80000 --write
```

## Step 1: rules, set once

If `trader/config.json` is missing, copy `config.example.json` from this folder and ask the
user for each value in plain words: capital (money they can afford to lose), max loss per
trade (₹1,500 default), max lots (2), premium outlay cap (50% of capital), cash buffer
(10%), daily loss limit (₹3,000), trades per day (3), stop after 2 losses, entry window
09:30-14:30 (13:30 on expiry day), flat by 15:15, broker (`paper`, `dhan` or `iifl`),
`"paper": true` until they have watched it work.

## Step 2: size

`lots = min(max loss / risk per lot, outlay cap, max lots, cash)`, where risk per lot =
(limit price - premium stop) x lot size + round-trip charges. Live funds: read them from the
broker connector (Dhan funds tool) and pass `--cash`. Lot sizes come from the option chain
(Nifty 65, Bank Nifty 30, Sensex 20, Crude 100, Natural Gas 1,250 as of Dec 2026);
trader/config.json `"lot_sizes"` overrides.

## Rules

- Day trading F&O loses most people money. Sizing keeps each loss small; it does not make a trade win.
- One order per plan. A refusal is an answer, not a reason to loosen the stop.

## What it never does

Never places an order, never sizes past the max loss, never sells options.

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
