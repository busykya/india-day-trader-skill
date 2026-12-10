#!/usr/bin/env python3
"""Order Executor (India): tickets, your yes, and the trade log. It never
talks to a broker itself. Claude places the order with your broker connector
(Dhan MCP, or Quantplay for IIFL) only after three gates:
  1. /india-risk passed this exact order today (fingerprint match)
  2. you typed an explicit yes for this one order in the chat
  3. you clicked "Allow once" on Claude's own card (order tool set to Needs approval)

  python3 ticket.py show
  python3 ticket.py approve --index 1 --reply "yes"
  python3 ticket.py result --index 1 --status placed --broker-id 52175 --fill 218.0
  python3 ticket.py paper --index 1 --fill 218.0          # paper mode: simulate the fill
  python3 ticket.py close --slug nifty-15-dec-25650-call --qty 65 --price 230 [--reason target]
  python3 ticket.py flatten --slug nifty-15-dec-25650-call --qty 65   # sell ticket by flat-by time
  python3 ticket.py log
INDmoney's connector is read-only: it can show prices and holdings, never place orders.
"""
import argparse
import os
import re
import sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, "..", "common")]  # own copy first, repo's common/ second
import india_market as m  # noqa: E402

YES = re.compile(r"^\s*(yes|y|haan|ha|han|place it|go ahead|confirm(ed)?)\b[\s.!]*", re.I)
NOT_YES = re.compile(r"\b(all|both|every|no|not|don'?t|wait|cancel)\b", re.I)


def fingerprint(o):
    import hashlib
    import json
    keys = ("symbol", "strike", "option_type", "expiry", "side", "quantity", "limit_price", "stop_loss", "target",
            "date")
    return hashlib.sha256(json.dumps({k: o.get(k) for k in keys}, sort_keys=True).encode()).hexdigest()[:16]


def load_state():
    return m.read_json(m.tpath("state", "broker.json"), {"log": []}) or {"log": []}


def save_state(st):
    m.write_json(m.tpath("state", "broker.json"), st)


def strike_txt(o):
    k = o.get("strike")
    return str(int(k)) if isinstance(k, float) and k.is_integer() else str(k)


def ready(o, risk, today):
    v = risk.get(fingerprint(o))
    if not v or v["date"] != today:
        return "NOT CHECKED: run /india-risk"
    return "READY" if v["verdict"] == "PASS" else "BLOCKED: " + "; ".join(v["reasons"])


def render(i, n, o, status, cfg):
    broker = o.get("broker") or cfg.get("broker", "paper")
    acct = "PAPER (simulated)" if o.get("paper", True) or broker == "paper" else "LIVE %s account" % broker.upper()
    lines = ["ORDER %d of %d  %s" % (i, n, acct),
             "  %s %d lot(s) = %d qty  %s %s %s  expiry %s" % (
                 o["side"], o.get("lots", 0), o["quantity"], o["symbol"], strike_txt(o), o.get("option_type", ""),
                 o.get("expiry")),
             "  %s %s  product %s  validity %s" % (o["order_type"], o.get("limit_price", "market"), o.get("product"),
                                                  o.get("validity", "DAY"))]
    if o["side"] == "BUY":
        lines += ["  stop-loss %s   target %s   flat by %s" % (o.get("stop_loss"), o.get("target"), o.get("flat_by")),
                  "  max loss about %s at the stop incl. charges (a stop can fill worse in a fast market)" %
                  m.inr(o.get("max_loss"))]
    lines.append("  %s" % status)
    if status == "READY" and broker == "dhan":
        lines.append("  Claude will call the Dhan connector's super-order tool with:")
        lines.append("    " + m.json.dumps(o["payloads"]["dhan_super_order"]))
    elif status == "READY" and broker == "iifl":
        lines.append("  Claude will call Quantplay's order tool (IIFL) with:")
        lines.append("    " + m.json.dumps(o["payloads"]["quantplay_iifl"]))
    elif status == "READY":
        lines.append("  Paper: nothing is sent; record the fill with `ticket.py paper`.")
    return "\n".join(lines)


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--now")
    a.add_argument("--config")
    sub = a.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show")
    p = sub.add_parser("approve")
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--reply", required=True, help="the user's reply, word for word")
    p = sub.add_parser("result")
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--status", choices=["placed", "denied", "failed", "rejected"], required=True)
    p.add_argument("--broker-id")
    p.add_argument("--fill", type=float)
    p.add_argument("--note")
    p = sub.add_parser("paper")
    p.add_argument("--index", type=int, required=True)
    p.add_argument("--fill", type=float, required=True)
    p = sub.add_parser("close")
    p.add_argument("--slug", required=True)
    p.add_argument("--qty", type=int, required=True)
    p.add_argument("--price", type=float, required=True)
    p.add_argument("--reason", default="manual")
    p = sub.add_parser("flatten")
    p.add_argument("--slug", required=True)
    p.add_argument("--qty", type=int, required=True)
    sub.add_parser("log")
    args = a.parse_args(argv)
    cfg = m.load_config(args.config)
    now = m.now_ist(args.now)
    today = str(now.date())
    doc = m.read_json(m.tpath("orders.json"), {"orders": []}) or {"orders": []}
    orders = doc.get("orders", [])
    risk = m.read_json(m.tpath("state", "risk.json"), {}) or {}
    st = load_state()

    def get(i):
        if not 1 <= i <= len(orders):
            raise SystemExit("no order %d" % i)
        return orders[i - 1]

    if args.cmd == "show":
        if not orders:
            print("No orders. Run /india-budget.")
        for i, o in enumerate(orders, 1):
            print(render(i, len(orders), o, ready(o, risk, today), cfg))
        return 0
    if args.cmd == "approve":
        o = get(args.index)
        status = ready(o, risk, today)
        reply = args.reply.strip()
        ok = bool(YES.match(reply)) and not NOT_YES.search(reply)
        named = re.findall(r"[A-Z]{3,}", reply.upper())
        if ok and any(n not in (o["symbol"], o.get("option_type"), "YES", "PLACE", "CONFIRM", "IT", "GO", "AHEAD", "BUY", "SELL", "LOT", "LOTS", "THE", "AND", "ORDER")
                      for n in named):
            ok = False
        if status != "READY":
            print("Not recorded: the order is %s." % status)
            return 4
        if not ok:
            print("Not recorded: %r is not an explicit yes for ORDER %d alone. Ask again." % (reply, args.index))
            return 4
        st["log"].append({"date": today, "at": now.strftime("%H:%M"), "event": "approved", "index": args.index,
                          "fingerprint": fingerprint(o), "reply": reply})
        save_state(st)
        print("Recorded your yes for ORDER %d. Now place it (paper: `ticket.py paper`)." % args.index)
        return 0
    if args.cmd in ("result", "paper"):
        o = get(args.index)
        fp = fingerprint(o)
        if not any(e.get("event") == "approved" and e.get("fingerprint") == fp and e["date"] == today
                   for e in st["log"]):
            raise SystemExit("no recorded yes for this order today")
        status = "placed" if args.cmd == "paper" else args.status
        fill = args.fill
        e = {"date": today, "at": now.strftime("%H:%M"), "event": status, "side": o["side"], "symbol": o["symbol"],
             "slug": o.get("slug"), "qty": o["quantity"], "fill": fill, "fingerprint": fp,
             "max_loss": o.get("max_loss"), "paper": args.cmd == "paper",
             "broker_id": getattr(args, "broker_id", None), "note": getattr(args, "note", None)}
        st["log"].append(e)
        save_state(st)
        if status == "placed":
            port = m.read_json(m.tpath("portfolio.json"), {}) or {}
            pos = port.setdefault("positions", {})
            pos[o.get("slug") or o["symbol"]] = pos.get(o.get("slug") or o["symbol"], 0) + o["quantity"]
            port.setdefault("avg", {})[o.get("slug") or o["symbol"]] = fill
            if port.get("cash") is not None and fill:
                port["cash"] = round(port["cash"] - fill * o["quantity"], 2)
            m.write_json(m.tpath("portfolio.json"), port)
        print("Logged %s for ORDER %d%s." % (status, args.index, " at %s" % fill if fill else ""))
        return 0
    if args.cmd == "close":
        port = m.read_json(m.tpath("portfolio.json"), {}) or {}
        avg = (port.get("avg") or {}).get(args.slug)
        pnl = round((args.price - avg) * args.qty, 2) if avg is not None else 0
        pos = port.setdefault("positions", {})
        pos[args.slug] = max(0, pos.get(args.slug, 0) - args.qty)
        if port.get("cash") is not None:
            port["cash"] = round(port["cash"] + args.price * args.qty, 2)
        m.write_json(m.tpath("portfolio.json"), port)
        for e in st["log"]:
            if e.get("slug") == args.slug and e.get("event") == "placed" and e["date"] == today:
                e["closed"] = True
        st["log"].append({"date": today, "at": now.strftime("%H:%M"), "event": "closed", "slug": args.slug,
                          "qty": args.qty, "price": args.price, "pnl": pnl, "reason": args.reason})
        save_state(st)
        print("Closed %d %s at %s: P&L %s before charges (%s)." % (args.qty, args.slug, args.price, m.inr(pnl),
                                                                   args.reason))
        return 0
    if args.cmd == "flatten":
        src = [o for o in orders if o.get("slug") == args.slug] or [{}]
        base = src[0]
        o = {"symbol": base.get("symbol"), "exchange": base.get("exchange"), "segment": base.get("segment"),
             "instrument": "OPTION", "strike": base.get("strike"), "option_type": base.get("option_type"),
             "expiry": base.get("expiry"), "slug": args.slug, "side": "SELL", "quantity": args.qty,
             "lot_size": base.get("lot_size"), "lots": args.qty // (base.get("lot_size") or args.qty),
             "order_type": "MARKET", "product": "INTRADAY", "date": today, "broker": base.get("broker"),
             "paper": base.get("paper", True), "why": "flat by %s" % base.get("flat_by")}
        o["payloads"] = {"dhan_super_order": {"note": "exit: cancel the super order's open legs first, then a "
                                                      "MARKET SELL", "transactionType": "SELL",
                                              "exchangeSegment": base.get("segment"), "productType": "INTRADAY",
                                              "orderType": "MARKET", "quantity": args.qty},
                         "quantplay_iifl": {"transaction_type": "SELL", "quantity": args.qty, "order_type": "MARKET",
                                            "product": "MIS"}}
        m.write_json(m.tpath("orders.json"), {"created": now.isoformat(), "orders": [o]})
        print("Wrote a MARKET SELL of %d %s to trader/orders.json. Next: /india-risk, then your yes." % (
            args.qty, args.slug))
        return 0
    if args.cmd == "log":
        for e in st["log"]:
            print(" ".join("%s=%s" % (k, v) for k, v in e.items() if v is not None))
        return 0


if __name__ == "__main__":
    sys.exit(main())
