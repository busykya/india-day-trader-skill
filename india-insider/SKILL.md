---
name: india-insider
description: >-
  Insider and Big-Money Tracker for Indian stocks (the India version of the
  Pelosi tracker). Reads NSE/BSE bulk deals (>= 0.5% of a company in a day),
  block deals (>= ₹10 crore, morning window) and SEBI PIT insider
  disclosures by promoters, directors and employees, filtered to the stocks
  you watch or hold, new ones only, with who bought, who sold, how much and
  net buying per stock. Use when the user says "who is buying", "any bulk
  deals", "block deal in", "promoter buying", "insider trades", "big money
  in X", "FII/MF buying in", or as a daily after-market check.
argument-hint: "[symbols]"
---

# india-insider

`${CLAUDE_SKILL_DIR}` is this skill's folder.

```bash
python3 "${CLAUDE_SKILL_DIR}/deals.py" --deals trader/deals/bulk.csv --deals trader/deals/block.csv
python3 "${CLAUDE_SKILL_DIR}/deals.py" --insider trader/deals/pit.json --symbols ETERNAL,HCLTECH
python3 "${CLAUDE_SKILL_DIR}/deals.py" --online          # NSE directly; often refused
```

## Getting the data

- Bulk and block deals: nseindia.com > Market Data > Large Deals (CSV download), or BSE's bulk/block
  deal pages; published after market hours each day. Web search "bulk deal <stock> today" finds
  press summaries: put the rows into a CSV with Date, Symbol, Client Name, Buy/Sell, Quantity
  Traded, Trade Price.
- Insider (PIT): nseindia.com > Corporate Filings > Insider Trading (JSON/CSV export).
- NSE often blocks scripts; `--online` then fails politely. Use the downloaded files.

## Reading it

- A fund buying in a bulk deal is a fact about yesterday, not a forecast. Say the date.
- Promoter buying from the market is a stronger signal than an inter-se transfer or ESOP; pledge
  creation is a risk flag. Say which it is.
- Big block sales often come from known holders exiting (PE funds, promoters for a stated reason).

## What it never does

Never treats a disclosure as a tip, never names a private individual beyond what the filing shows,
never trades on it.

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
