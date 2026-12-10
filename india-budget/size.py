#!/usr/bin/env python3
"""Budget Manager (India): sizes an option BUY in whole lots so the loss at the
premium stop, plus charges, fits your max loss per trade, and writes ONE
proposed order to trader/orders.json. Nothing is placed.

  python3 size.py                     # trader/plan.json + trader/config.json
  python3 size.py --write
  python3 size.py --capital 100000 --max-loss 1500 --write

Lots = the smallest of: max loss / risk per lot, premium outlay cap, max lots,
cash available. A premium stop too far for even one lot is a plain refusal.
The order carries a broker-neutral ticket plus the payload shapes for Dhan
(super order: entry + target + stop-loss in one) and for Quantplay (IIFL).
"""
import argparse
import datetime as dt
import math
import os
import sys
import uuid

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, "..", "common")]  # own copy first, repo's common/ second
import india_market as m  # noqa: E402

DEFAULTS = {"capital": 100000, "max_loss_per_trade": 1500, "max_lots": 2, "max_premium_outlay_pct": 50,
            "cash_buffer_pct": 10, "limit_buffer_pct": 1.0, "broker": "paper", "paper": True}


def size(plan, cfg, cash=None):
    c = dict(DEFAULTS)
    c.update(cfg)
    o = plan.get("option")
    if not o:
        return None, "the plan has no option leg: run /india-exit with --chain"
    lot = o["lot"]
    prem, stop, tgt = o["premium"], o["stop"], o["target"]
    ex = plan["exchange"]
    commodity = ex == "MCX"
    limit_px = m.tick_round(prem * (1 + c["limit_buffer_pct"] / 100))
    ch1 = m.round_trip_charges(limit_px, stop, lot, ex, cfg, commodity)["total"]
    risk_lot = (limit_px - stop) * lot + ch1
    if risk_lot <= 0:
        return None, "premium stop is not below the premium"
    usable = c["capital"] * (1 - c["cash_buffer_pct"] / 100)
    if cash is not None:
        usable = min(usable, cash)
    limits = {
        "max loss": int(c["max_loss_per_trade"] // risk_lot),
        "premium outlay cap": int((c["capital"] * c["max_premium_outlay_pct"] / 100) // (prem * lot)),
        "max lots": int(c["max_lots"]),
        "cash": int(usable // (prem * lot)),
    }
    lots = min(limits.values())
    bound = min(limits, key=limits.get)
    if lots < 1:
        return None, ("one lot risks %s (limit %s -> stop %s x %d + charges), more than your max loss %s"
                      % (m.inr(risk_lot), limit_px, stop, lot, m.inr(c["max_loss_per_trade"]))
                      if bound == "max loss" else "one lot does not fit the %s limit" % bound)
    qty = lots * lot
    ch = m.round_trip_charges(limit_px, stop, qty, ex, cfg, commodity)
    seg = {"NSE": "NSE_FNO", "BSE": "BSE_FNO", "MCX": "MCX_COMM"}[ex]
    corr = "idt-" + uuid.uuid4().hex[:10]
    order = {
        "symbol": plan["symbol"], "exchange": ex, "segment": seg, "instrument": "OPTION",
        "strike": o["strike"], "option_type": o["type"], "expiry": o["expiry"], "slug": o.get("slug"),
        "side": "BUY", "lots": lots, "lot_size": lot, "quantity": qty, "order_type": "LIMIT",
        "limit_price": limit_px, "stop_loss": stop, "target": tgt, "product": "INTRADAY",
        "validity": "DAY", "flat_by": plan["flat_by"], "date": plan["date"],
        "underlying": plan["underlying"], "setup": plan.get("setup"),
        "max_loss": m.r2((limit_px - stop) * qty + ch["total"]),
        "max_gain": m.r2((tgt - limit_px) * qty - ch["total"]), "charges": ch,
        "outlay": m.r2(limit_px * qty), "bound_by": bound, "limits": limits,
        "paper": bool(c.get("paper", True)), "broker": c.get("broker", "paper"), "correlation_id": corr,
        "why": "%s %s %s %s: %d lot(s) of %d, bound by %s" % (
            plan.get("setup", "plan"), plan["symbol"], int(o["strike"]), o["type"], lots, lot, bound),
    }
    order["payloads"] = {
        # Dhan super order: entry + target + stop-loss legs together (docs.dhanhq.co, v2 super orders)
        "dhan_super_order": {"correlationId": corr, "transactionType": "BUY", "exchangeSegment": seg,
                             "productType": "INTRADAY", "orderType": "LIMIT",
                             "securityId": "<look up with the Dhan connector: %s %s %s %s>" % (
                                 plan["symbol"], o["expiry"], int(o["strike"]), o["type"]),
                             "quantity": qty, "price": limit_px, "targetPrice": tgt, "stopLossPrice": stop,
                             "trailingJump": 0},
        "quantplay_iifl": {"exchange": "NFO" if ex == "NSE" else ("BFO" if ex == "BSE" else "MCX"),
                           "symbol": "%s %s %s %s" % (plan["symbol"], o["expiry"], int(o["strike"]), o["type"]),
                           "transaction_type": "BUY", "quantity": qty, "order_type": "LIMIT",
                           "price": limit_px, "product": "MIS", "stoploss": stop, "target": tgt},
    }
    return order, None


def describe(o):
    return "\n".join([
        "ORDER (proposed, nothing placed)%s" % ("  PAPER" if o["paper"] else "  LIVE ACCOUNT"),
        "  BUY %d lot(s) = %d qty  %s %s %s  expiry %s" % (o["lots"], o["quantity"], o["symbol"],
                                                          int(o["strike"]), o["option_type"], o["expiry"]),
        "  limit %s  stop-loss %s  target %s  product INTRADAY, flat by %s" % (
            o["limit_price"], o["stop_loss"], o["target"], o["flat_by"]),
        "  outlay %s   max loss %s at the stop incl. %s charges   gain at target %s" % (
            m.inr(o["outlay"]), m.inr(o["max_loss"]), m.inr(o["charges"]["total"]), m.inr(o["max_gain"])),
        "  sized by: %s  (limits: %s)" % (o["bound_by"], ", ".join("%s %d" % kv for kv in o["limits"].items())),
        "  Next: /india-risk checks it. A stop can fill worse in a fast market or a gap."])


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--plan")
    a.add_argument("--config")
    a.add_argument("--capital", type=float)
    a.add_argument("--max-loss", type=float)
    a.add_argument("--max-lots", type=int)
    a.add_argument("--cash", type=float, help="available funds (from the broker connector)")
    a.add_argument("--now")
    a.add_argument("--write", action="store_true")
    a.add_argument("--json", action="store_true")
    args = a.parse_args(argv)
    cfg = m.load_config(args.config)
    for k, v in (("capital", args.capital), ("max_loss_per_trade", args.max_loss), ("max_lots", args.max_lots)):
        if v is not None:
            cfg[k] = v
    plan = m.read_json(args.plan or m.tpath("plan.json"))
    if not plan:
        raise SystemExit("no plan: run /india-exit first")
    today = m.now_ist(args.now).date()
    if plan["date"] != str(today):
        raise SystemExit("the plan is for %s, today is %s: make a new plan" % (plan["date"], today))
    port = m.read_json(m.tpath("portfolio.json"), {}) or {}
    cash = args.cash if args.cash is not None else port.get("cash")
    order, err = size(plan, cfg, cash)
    if err:
        print("REFUSED: " + err)
        return 2
    if args.write:
        m.write_json(m.tpath("orders.json"), {"created": m.now_ist(args.now).isoformat(), "orders": [order]})
    print(m.json.dumps(order, indent=2) if args.json else describe(order))
    return 0


if __name__ == "__main__":
    sys.exit(main())
