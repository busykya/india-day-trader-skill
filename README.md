# India Day Trader: 11 Claude Skills for Nifty, Bank Nifty, Sensex and MCX Intraday Trading

**[Website](https://busykya.github.io/india-day-trader-skill/)** · [Install](#install) · [FAQ](#faq)


11 Claude skills for intraday trading in Indian markets: **Nifty, Bank Nifty,
Sensex, NSE stock options and MCX crude oil / natural gas.** Scan for setups,
read the news and the option chain, time the entry with ORB + VWAP + CPR, set the
stop, target and strike before you enter, replay the trade 10,000 times, size it
in lots with every charge counted, check it against your rules, and send it to
your broker only after you say yes.

By **Prabhat Kumar Malviya** ([@busykya](https://github.com/busykya)). Adapted
for India from Jake Schincariol's MIT-licensed
[Day Trader skill pack](https://github.com/Jakeschincariol/day-trader-skill)
(US stocks): new market engine, option-buying flow, Indian brokers and data.

Free, MIT, standard-library Python 3.8+. Nothing to pip install.

> **Not investment advice.** SEBI's own study found that over nine in ten
> individual F&O traders lose money. This is software that reads data and does
> arithmetic. Paper trading is the default and nothing is ever placed without your yes.

## Install

Paste into Claude:

```
https://github.com/busykya/india-day-trader-skill

install skill
```

Or in Claude Code:

```
/plugin marketplace add busykya/india-day-trader-skill
/plugin install india-day-trader-skill@india-day-trader-skill
```

Or clone and run the installer (it copies the shared engine `common/india_market.py` into every
skill folder, then into `~/.claude/skills/`):

```bash
git clone https://github.com/busykya/india-day-trader-skill.git
sh india-day-trader-skill/install.sh
```

**Installing by hand or from the URL:** every skill folder needs its own copy of
`common/india_market.py` next to its script. Inside this repo the scripts also find it in `common/`.

## The eleven

| command | job | what it does |
| --- | --- | --- |
| `/india-scanner` | Chart Scanner | 20-day breakouts on volume, NR7, inside days, narrow CPR, ORB breaks, and the option-chain read: PCR, call/put walls, max pain, ATM straddle |
| `/india-news` | News Monitor | Tags results, orders, deals, block deals, ratings, SEBI/RBI, promoter, F&O ban and macro (Fed, crude, rupee, GIFT Nifty) headlines; new only |
| `/india-entry` | Entry Timer | First 5-minute close beyond the opening range AND VWAP AND the CPR: CE or PE |
| `/india-exit` | Exit Planner | Underlying stop/target, the strike (ITM on expiry day), premium stop/target from delta and gamma, flat-by time |
| `/india-timemachine` | Time Machine | 10,000 replays from the instrument's own bars + every past session the rule fired, in R and ₹ per lot after time decay |
| `/india-budget` | Budget Manager | Lots that fit your max loss including brokerage, STT 0.15%, exchange charges, GST and stamp duty |
| `/india-risk` | Risk Manager | PASS/BLOCK: daily loss, trades/day, loss streak, entry window, expiry-day cut-off, F&O ban, spread, events, duplicates |
| `/india-broker` | Order Executor | Dhan (official MCP, super orders), IIFL (via Quantplay), paper. Your yes + Claude's Allow once, every order |
| `/india-alerts` | Price Alerts | Stop, target, option premium, flat-by, opening bell; NSE/BSE/MCX hours, holidays, today's expiry |
| `/india-analyst` | Earnings Analyst | Quarterly results YoY/QoQ, margins, TTM, other-income and exceptional-item flags |
| `/india-insider` | Insider Tracker | Bulk deals, block deals and SEBI PIT insider disclosures on your stocks |

## One trade, start to finish

```
scanner -> news -> entry -> exit -> timemachine -> budget -> risk -> broker
alerts: stop, target, option stop, flat by 15:15 (while it is open)
news / analyst / insider (daily)
```

Everything lands in a `trader/` folder: `watchlist.json`, `entry.json`,
`plan.json`, `orders.json`, `state/` (risk verdicts, broker log, alerts seen).

## Data: your connectors first

The scripts read files, so they work anywhere. Claude fills those files from
the tools you already have connected:

- **INDmoney MCP** (read-only): `get_indian_stocks_ohlc` (5-minute and daily
  candles), `get_indian_stocks_option_chain` (OI, IV, Greeks, bid/ask; NSE,
  BSE and MCX), `get_indian_stocks_details` (quotes, news, analyst views).
- **NSE bhavcopy / NSE market tools**: top movers, volume leaders, sector
  movers, history.
- **Dhan MCP**: live quotes, option chain with Greeks, funds, positions, orders.
- **Yahoo Finance** (`^NSEI`, `^NSEBANK`, `^BSESN`, `SYMBOL.NS`) is the free
  fallback when the network allows it. MCX has no free feed: use a connector.

## Brokers

| broker | how | orders |
| --- | --- | --- |
| Dhan | Dhan's own MCP server (docs.dhanhq.co/mcp), added as a connector | yes, incl. super orders; set order tools to **Needs approval** |
| IIFL | Quantplay's hosted MCP for IIFL XTS (quantplay.tech/brokers/iifl) | needs Quantplay PRO + the "place orders" permission |
| INDmoney | mcp.indmoney.com/mcp | **read-only by design**: data and holdings only |
| paper | built in (default) | simulated fills in `trader/state/broker.json` |

## Facts built in (checked 10 Dec 2026; all overridable in `trader/config.json`)

- NSE/BSE 09:15-15:30 IST; MCX 09:00-23:30 (23:55 while the US is on winter time).
- NSE 2026 trading holidays from circular 212/2025; 2027 dates are **tentative**
  (NSE had not published them) - add official dates to `"extra_holidays"`.
- Weekly expiries: Nifty on Tuesday (NSE), Sensex on Thursday (BSE). Bank Nifty
  and other NSE indices monthly (last Tuesday). Holiday = previous trading day.
- Lots: Nifty 65, Bank Nifty 30, Sensex 20, Crude Oil 100, Natural Gas 1,250.
- STT on options 0.15% of premium on the sell side (from 1 Apr 2026).
- Freeze quantities in `config.example.json` are placeholders: check your broker.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

Offline: synthetic Nifty bars and chain, plus the real Sensex pivot of 9 Dec 2026.

## Fine print

- **A stop is a plan, not a guarantee.** Gaps and fast markets fill stops worse.
- **The Time Machine is a simulation** from recent bars: results, RBI, Fed and
  expiry-day moves are not in it.
- **Free data is delayed and unofficial.** Check your broker's price before acting.
- **Taxes:** intraday F&O is business income in India. Not tax advice.

MIT. See LICENSE.

## FAQ

**Does it trade automatically?**
No. Paper trading is the default. With a connected broker, every order needs your yes and Claude's own approval step.

**Which markets does it cover?**
Nifty, Bank Nifty, Sensex, NSE stock options, and MCX crude oil and natural gas.

**Which brokers does it work with?**
Dhan through its official MCP server, IIFL through Quantplay, and paper trading. INDmoney is read-only, for data.

**Is it free?**
Yes, under the MIT licence. Claude, broker and data services may have their own costs.

## Related projects

- [SAFETRADE: read-only price action analysis for Indian markets](https://github.com/busykya/safetrade-intraday-intelligence)
