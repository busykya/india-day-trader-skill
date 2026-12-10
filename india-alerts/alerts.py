#!/usr/bin/env python3
"""Price Alerts (India): rings once when a price, a stop, a target, a time or
the opening bell hits. Knows NSE/BSE (09:15-15:30) and MCX (09:00-23:30/23:55)
hours, the 2026 holidays and index expiry days.

  python3 alerts.py clock                                  # NSE/BSE/MCX open?, today's expiries
  python3 alerts.py add --from-plan                        # stop, target, flat-by from trader/plan.json
  python3 alerts.py add --symbol NIFTY --above 26050
  python3 alerts.py add --symbol CRUDEOIL --below 7580
  python3 alerts.py add --symbol nifty-15-dec-25650-call --below 206.6 --label "option stop"
  python3 alerts.py add --at 15:15 --label "flat by close"
  python3 alerts.py add --opening-bell [--exchange MCX]
  python3 alerts.py check --quotes quotes.json             # {"NIFTY": 26012.5, "nifty-...-call": 221}
  python3 alerts.py check                                  # Yahoo quotes for NSE/BSE names, if reachable
  python3 alerts.py list | reset ID
An alert is information, never an order.
"""
import argparse
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, "..", "common")]  # own copy first, repo's common/ second
import india_market as m  # noqa: E402


def load():
    return m.read_json(m.tpath("alerts.json"), {"rules": []}) or {"rules": []}


def state():
    return m.read_json(m.tpath("state", "alerts.json"), {}) or {}


def add_rule(doc, rule):
    rule.setdefault("id", "%s-%s-%d" % ((rule.get("symbol") or "clock").lower(), rule["type"], len(doc["rules"]) + 1))
    doc["rules"] = [r for r in doc["rules"] if r["id"] != rule["id"]] + [rule]
    return rule


def quote_for(sym, quotes):
    if sym in quotes:
        return quotes[sym]
    if sym.upper() in quotes:
        return quotes[sym.upper()]
    if m.yahoo_symbol(sym) and "-" not in sym:
        try:
            return m.fetch_yahoo(sym, "1d", "1m")[-1]["c"]
        except Exception:
            return None
    return None


def check(doc, st, now, quotes, cfg):
    rang, watched = [], 0
    today = str(now.date())
    for r in doc["rules"]:
        if r.get("date") and r["date"] != today:
            continue
        key = r["id"]
        last = st.get(key)
        once_per_day = r["type"] in ("time", "opening_bell", "pct")
        if last and (not once_per_day or last.startswith(today)):
            continue
        watched += 1
        hit, msg = False, ""
        if r["type"] == "time":
            ex = r.get("exchange", "NSE")
            if m.is_trading_day(now.date(), ex, cfg) and now.strftime("%H:%M") >= r["at"]:
                hit, msg = True, "%s: it is %s IST" % (r.get("label", "time"), now.strftime("%H:%M"))
        elif r["type"] == "opening_bell":
            stt = m.market_status(now, r.get("exchange", "NSE"), cfg)
            if stt["open"]:
                hit, msg = True, "%s is open" % r.get("exchange", "NSE")
        else:
            px = quote_for(r["symbol"], quotes)
            if px is None:
                continue
            if r["type"] == "above" and px >= r["price"]:
                hit = True
            elif r["type"] == "below" and px <= r["price"]:
                hit = True
            elif r["type"] == "pct" and r.get("ref"):
                ch = (px - r["ref"]) / r["ref"] * 100
                hit = abs(ch) >= r["pct"]
            if hit:
                msg = "%s %s %s (%s)%s" % (r["symbol"], px, {"above": ">=", "below": "<="}.get(r["type"], "moved"),
                                           r.get("price", r.get("pct")), " - " + r["label"] if r.get("label") else "")
        if hit:
            st[key] = now.strftime("%Y-%m-%d %H:%M")
            rang.append((r, msg))
    return rang, watched


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--now")
    a.add_argument("--config")
    sub = a.add_subparsers(dest="cmd", required=True)
    sub.add_parser("clock")
    p = sub.add_parser("add")
    p.add_argument("--from-plan", action="store_true")
    p.add_argument("--symbol")
    p.add_argument("--above", type=float)
    p.add_argument("--below", type=float)
    p.add_argument("--pct", type=float)
    p.add_argument("--ref", type=float, help="reference price for --pct (previous close)")
    p.add_argument("--at")
    p.add_argument("--opening-bell", action="store_true")
    p.add_argument("--exchange", default="NSE")
    p.add_argument("--label")
    p.add_argument("--today-only", action="store_true")
    p = sub.add_parser("check")
    p.add_argument("--quotes", help="JSON {symbol_or_option_slug: price}")
    sub.add_parser("list")
    p = sub.add_parser("reset")
    p.add_argument("id")
    args = a.parse_args(argv)
    cfg = m.load_config(args.config)
    now = m.now_ist(args.now)
    today = now.date()
    if args.cmd == "clock":
        for ex in ("NSE", "BSE", "MCX"):
            s = m.market_status(now, ex, cfg)
            sess = m.session(today, ex, cfg)
            print("%s %s%s" % (ex, "OPEN until %s" % s["closes"] if s["open"] else s["phase"].upper(),
                               "" if s["open"] else ", next open %s" % s.get("next_open", s.get("opens"))) +
                  ("  (today %s-%s)" % (sess[0].strftime("%H:%M"), sess[1].strftime("%H:%M")) if sess else ""))
        exp = [s for s in m.INDICES if m.is_expiry_day(s, today, cfg)]
        print("Index expiry today: %s" % (", ".join(exp) or "none"))
        for s in m.INDICES:
            print("  next %s expiry %s" % (s, m.expiries(s, today, 1, cfg)[0]))
        if not m.calendar_known(today):
            print("WARNING: holiday list unknown for %d" % today.year)
        return 0
    doc, st = load(), state()
    if args.cmd == "add":
        new = []
        if args.from_plan:
            plan = m.read_json(m.tpath("plan.json"))
            if not plan:
                raise SystemExit("no trader/plan.json")
            u, o, up = plan["underlying"], plan.get("option"), plan["side"] == "CE"
            d = plan["date"]
            new.append(add_rule(doc, {"id": "plan-stop", "symbol": plan["symbol"], "type": "below" if up else "above",
                                      "price": u["stop"], "label": "STOP (underlying)", "date": d}))
            new.append(add_rule(doc, {"id": "plan-target", "symbol": plan["symbol"], "type": "above" if up else "below",
                                      "price": u["target"], "label": "TARGET (underlying)", "date": d}))
            if o and o.get("slug"):
                new.append(add_rule(doc, {"id": "plan-opt-stop", "symbol": o["slug"], "type": "below",
                                          "price": o["stop"], "label": "option premium stop", "date": d}))
            new.append(add_rule(doc, {"id": "plan-flat", "type": "time", "at": plan["flat_by"],
                                      "exchange": plan["exchange"], "label": "flat by %s" % plan["flat_by"],
                                      "date": d}))
        elif args.opening_bell:
            new.append(add_rule(doc, {"id": "bell-" + args.exchange.lower(), "type": "opening_bell",
                                      "exchange": args.exchange}))
        elif args.at:
            new.append(add_rule(doc, {"type": "time", "at": args.at, "exchange": args.exchange,
                                      "label": args.label or args.at}))
        elif args.symbol and (args.above is not None or args.below is not None):
            t = "above" if args.above is not None else "below"
            new.append(add_rule(doc, {"symbol": args.symbol, "type": t, "price": args.above if t == "above" else
                                      args.below, "label": args.label}))
        elif args.symbol and args.pct:
            new.append(add_rule(doc, {"symbol": args.symbol, "type": "pct", "pct": args.pct, "ref": args.ref,
                                      "label": args.label}))
        else:
            raise SystemExit("nothing to add")
        if args.today_only:
            for r in new:
                r["date"] = str(today)
        m.write_json(m.tpath("alerts.json"), doc)
        for r in new:
            print("ADDED %s: %s" % (r["id"], {k: v for k, v in r.items() if k != "id" and v is not None}))
        return 0
    if args.cmd == "list":
        for r in doc["rules"]:
            print("%-22s %s  last rang: %s" % (r["id"], {k: v for k, v in r.items() if k != "id" and v is not None},
                                              st.get(r["id"], "never")))
        return 0
    if args.cmd == "reset":
        st.pop(args.id, None)
        m.write_json(m.tpath("state", "alerts.json"), st)
        print("reset", args.id)
        return 0
    quotes = m.read_json(args.quotes, {}) if args.quotes else {}
    rang, watched = check(doc, st, now, quotes, cfg)
    m.write_json(m.tpath("state", "alerts.json"), st)
    if not rang:
        print("Nothing hit at %s IST. %d rule(s) watched." % (now.strftime("%H:%M"), watched))
        return 1
    for r, msg in rang:
        print("ALERT " + msg)
        if r.get("id", "").startswith("plan-flat"):
            print("  Close anything still open: /india-broker flatten, then /india-risk and your yes.")
        if r.get("id") in ("plan-stop", "plan-target", "plan-opt-stop"):
            print("  If a super order / SL is at the broker it has probably filled: check positions, then "
                  "`ticket.py close`.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
