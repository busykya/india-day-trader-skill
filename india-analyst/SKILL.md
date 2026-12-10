---
name: india-analyst
description: >-
  Earnings Analyst for Indian companies. Lines up quarterly results from the
  NSE/BSE filing (or the press release or Screener.in) and says what changed:
  revenue, EBITDA, PAT, EPS, margins, year-on-year against the same quarter,
  quarter-on-quarter, trailing twelve months, and flags other income,
  exceptional items and margin swings. Checks whether the next results date
  falls inside a planned trade. Use when the user says "how were TCS's
  results", "analyse the quarter", "is revenue growing", "compare margins",
  "results this week?", or before trading a stock around its results.
argument-hint: "[symbol]"
---

# india-analyst

`${CLAUDE_SKILL_DIR}` is this skill's folder.

```bash
python3 "${CLAUDE_SKILL_DIR}/results.py" --input trader/results/HCLTECH.json
python3 "${CLAUDE_SKILL_DIR}/results.py" --input q.json --metrics trader/metrics.json
```

## Getting the numbers

1. The source of truth is the company's filed results on NSE/BSE (Corporate filings >
   Financial results) and its investor-relations press release. Screener.in's quarterly table
   is a fast cross-check. Use consolidated figures unless the user asks for standalone.
2. Write `trader/results/<SYMBOL>.json` (₹ crore) with at least 5 quarters so the latest has a
   year-ago match: `{"symbol", "unit": "crore", "source", "quarters": [{"period": "Q2FY27",
   "end": "2026-09-30", "revenue", "ebitda", "other_income", "exceptional", "pat", "eps"}]}`.
   Say which source each number came from. For banks use net interest income as revenue and
   leave EBITDA empty.
3. INDmoney `get_indian_stocks_details` with `segments=["analyst"]` gives consensus and targets:
   report them as other people's estimates.
4. Next results date: NSE/BSE board-meeting intimation or event calendar. Say where it came from.

## Writing it up

One line on the quarter (revenue, PAT, EPS, YoY), one on margins, one on anything unusual (other
income, exceptional item, missing data), the source links. If results fall inside a planned
trade or overnight hold: say it before india-exit sets the stop. A stop does not protect against a gap.

## What it never does

Never calls a stock cheap, expensive, a buy or a sell, never invents a number.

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
