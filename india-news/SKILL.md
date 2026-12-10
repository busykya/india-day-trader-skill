---
name: india-news
description: >-
  News Monitor for Indian markets. Tracks what moves the stocks and indices
  you watch: results, order wins, deals, block/bulk deals, broker ratings,
  SEBI/RBI actions, promoter and pledge news, fund raises, management
  changes, F&O ban, corporate actions, and macro (Fed, crude, rupee, GIFT
  Nifty, FII/DII). Tags each headline HIGH/MED/LOW with its tone, IST time,
  newest first, and never repeats one. Use when the user says "any news on",
  "why is X moving", "morning briefing", "pre-market news", "global cues",
  "what can affect today's market", "check my watchlist news", or after
  india-scanner.
argument-hint: "[tickers]"
---

# india-news

`${CLAUDE_SKILL_DIR}` is this skill's folder.

```bash
python3 "${CLAUDE_SKILL_DIR}/news.py" --input trader/news/today.json      # headlines you collected
python3 "${CLAUDE_SKILL_DIR}/news.py" --tickers TCS,ETERNAL --hours 12     # Google News, if reachable
```

## Collecting headlines

1. For each ticker: INDmoney `get_indian_stocks_details` with `segments=["news"]`, and a web
   search "<company> share news today". Save as a list of
   `{"title", "time" (IST "YYYY-MM-DD HH:MM"), "source", "symbol", "url"}` to `trader/news/today.json`.
2. Macro (before 9:15): US close and the Fed, Asia, GIFT Nifty, Brent/WTI and EIA, dollar
   index and USD/INR, FII/DII cash numbers (NSE provisional, about 6-7 pm). Symbol "MACRO".
3. Event calendar: results dates (NSE/BSE event calendar, company IR), RBI MPC, Budget, US
   CPI/NFP/FOMC (in IST, they move one hour later in winter), EIA crude (Wednesday) and gas
   storage (Thursday) for MCX. Put event days into trader/config.json `"events"` so india-risk
   can warn or block.

## Rules

- Report what was said, with the source and the time. No adjectives the facts don't support.
- A HIGH item on a watched stock (results, SEBI action, deal, block deal) before the open
  means: say it first, and say whether a planned trade is exposed to it.
- Results due inside the trade window = gap risk. A stop does not protect against a gap.
- Headlines are often hours old by the time they show up. Say how old.

## What it never does

Never trades on a headline, never invents a reason for a move, never repeats an item already shown.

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
