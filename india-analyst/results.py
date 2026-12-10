#!/usr/bin/env python3
"""Earnings Analyst (India): lines up a company's quarterly results and says
what changed: revenue, EBITDA, PAT, EPS, margins, year-on-year (same quarter
last year) and quarter-on-quarter, plus the trailing twelve months.

  python3 results.py --input hcltech_quarters.json
  python3 results.py --input q.json --metrics trader/metrics.json

Input (₹ crore; fill it from the NSE/BSE results filing, the company's press
release, or Screener.in's quarterly table, and say which):
  {"symbol": "HCLTECH", "unit": "crore", "source": "...", "quarters": [
     {"period": "Q2FY27", "end": "2026-09-30", "revenue": 31942, "ebitda": 7210,
      "other_income": 410, "exceptional": 0, "pat": 4235, "eps": 15.6}, ...]}
Consolidated numbers unless the file says otherwise. Flags: other income or
exceptional items that make up a big part of profit, margin swings over 2
points, and quarters missing for the YoY comparison.
"""
import argparse
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, "..", "common")]  # own copy first, repo's common/ second
import india_market as m  # noqa: E402


def pct(a, b):
    if a is None or b in (None, 0):
        return None
    return round((a - b) / abs(b) * 100, 1)


def analyse(doc):
    qs = sorted(doc["quarters"], key=lambda q: q["end"])
    rows = []
    for i, q in enumerate(qs):
        yoy = next((p for p in qs if p["end"][:4] == str(int(q["end"][:4]) - 1) and p["end"][5:7] == q["end"][5:7]),
                   None)
        prev = qs[i - 1] if i else None
        rev = q.get("revenue")
        r = {"period": q["period"], "end": q["end"], "revenue": rev, "pat": q.get("pat"), "eps": q.get("eps"),
             "ebitda_margin": round(q["ebitda"] / rev * 100, 1) if q.get("ebitda") and rev else None,
             "pat_margin": round(q["pat"] / rev * 100, 1) if q.get("pat") is not None and rev else None,
             "rev_yoy": pct(rev, yoy and yoy.get("revenue")), "pat_yoy": pct(q.get("pat"), yoy and yoy.get("pat")),
             "eps_yoy": pct(q.get("eps"), yoy and yoy.get("eps")), "rev_qoq": pct(rev, prev and prev.get("revenue")),
             "pat_qoq": pct(q.get("pat"), prev and prev.get("pat")), "flags": []}
        oi, ex = q.get("other_income") or 0, q.get("exceptional") or 0
        if q.get("pat") and oi > 0.25 * q["pat"]:
            r["flags"].append("other income is %.0f%% of PAT" % (oi / q["pat"] * 100))
        if q.get("pat") and abs(ex) > 0.1 * abs(q["pat"]):
            r["flags"].append("exceptional item %s cr" % ex)
        if prev and r["ebitda_margin"] is not None and prev.get("ebitda") and prev.get("revenue"):
            pm = prev["ebitda"] / prev["revenue"] * 100
            if abs(r["ebitda_margin"] - pm) >= 2:
                r["flags"].append("EBITDA margin %+.1f pts QoQ" % (r["ebitda_margin"] - pm))
        if yoy is None:
            r["flags"].append("no same-quarter-last-year data")
        rows.append(r)
    last4 = qs[-4:]
    ttm = None
    if len(last4) == 4:
        ttm = {k: round(sum(q.get(k) or 0 for q in last4), 2) for k in ("revenue", "pat", "eps")}
    return {"symbol": doc.get("symbol"), "unit": doc.get("unit", "crore"), "source": doc.get("source"),
            "rows": rows, "ttm": ttm}


def fmt(x, suf=""):
    return "-" if x is None else ("%+.1f%s" % (x, suf) if suf == "%" else "%s%s" % (x, suf))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--input", required=True)
    a.add_argument("--last", type=int, default=5)
    a.add_argument("--metrics")
    a.add_argument("--json", action="store_true")
    args = a.parse_args(argv)
    res = analyse(m.read_json(args.input))
    if args.metrics:
        cur = m.read_json(args.metrics, {}) or {}
        last = res["rows"][-1]
        cur[res["symbol"]] = {"period": last["period"], "rev_yoy": last["rev_yoy"], "pat_yoy": last["pat_yoy"],
                              "ebitda_margin": last["ebitda_margin"], "ttm": res["ttm"], "source": res["source"]}
        m.write_json(args.metrics, cur)
    if args.json:
        print(m.json.dumps(res, indent=2))
        return 0
    print("%s quarterly results (%s, ₹ %s)" % (res["symbol"], res["source"] or "source not given", res["unit"]))
    print("  %-8s %10s %7s %7s %9s %7s %7s %7s %7s" % ("period", "revenue", "YoY", "QoQ", "PAT", "YoY", "EBITDA%",
                                                      "PAT%", "EPS"))
    for r in res["rows"][-args.last:]:
        print("  %-8s %10s %7s %7s %9s %7s %7s %7s %7s" % (r["period"], r["revenue"], fmt(r["rev_yoy"], "%"),
                                                          fmt(r["rev_qoq"], "%"), r["pat"], fmt(r["pat_yoy"], "%"),
                                                          fmt(r["ebitda_margin"]), fmt(r["pat_margin"]), r["eps"]))
        for f in r["flags"]:
            print("           ! " + f)
    if res["ttm"]:
        print("  TTM: revenue %s, PAT %s, EPS %s" % (res["ttm"]["revenue"], res["ttm"]["pat"], res["ttm"]["eps"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
