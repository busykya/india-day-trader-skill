#!/usr/bin/env python3
"""Insider & Big-Money Tracker (India): bulk deals, block deals and insider
(SEBI PIT) disclosures, filtered to the stocks you watch or hold, new ones
only, with who bought, who sold and how much.

  python3 deals.py --deals bulk.csv --deals block.csv          # NSE large-deal CSV downloads
  python3 deals.py --deals largedeal.json                       # NSE /api/snapshot-capital-market-largedeal
  python3 deals.py --insider pit.json                           # NSE /api/corporates-pit JSON or CSV
  python3 deals.py --online                                     # try NSE directly (often blocked by NSE)
  python3 deals.py ... --symbols ETERNAL,HCLTECH --all

Bulk deal: one client trades >= 0.5% of a company's shares in a day. Block
deal: >= ₹10 crore in the special morning window. PIT: promoters, directors
and employees must disclose trades within 2 trading days. These are public
disclosures, not inside information, and they are often days old.
"""
import argparse
import csv
import hashlib
import io
import os
import sys
import urllib.request

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, "..", "common")]  # own copy first, repo's common/ second
import india_market as m  # noqa: E402

NSE = "https://www.nseindia.com"


def nse_get(path):
    """NSE wants a browser-like session cookie first. Frequently refused."""
    import http.cookiejar
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    hdr = {"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Referer": NSE + "/"}
    op.open(urllib.request.Request(NSE, headers=hdr), timeout=15).read()
    return m.json.loads(op.open(urllib.request.Request(NSE + path, headers=hdr), timeout=20).read())


def norm_key(d):
    return {k.strip().lower().replace(" ", "_").replace(".", "").replace("/", "_"): v for k, v in d.items()}


def g(d, *keys):
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse_deals(path_or_doc, kind_hint=None):
    if isinstance(path_or_doc, str) and os.path.exists(path_or_doc):
        raw = open(path_or_doc, encoding="utf-8-sig").read()
        kind_hint = kind_hint or ("block" if "block" in path_or_doc.lower() else
                                  "bulk" if "bulk" in path_or_doc.lower() else None)
        if raw.lstrip().startswith(("{", "[")):
            doc = m.json.loads(raw)
        else:
            doc = list(csv.DictReader(io.StringIO(raw)))
    else:
        doc = path_or_doc
    rows = []
    if isinstance(doc, dict):
        for k, kind in (("BULK_DEALS_DATA", "bulk"), ("BLOCK_DEALS_DATA", "block"), ("SHORT_DEALS_DATA", "short"),
                        ("data", kind_hint)):
            for r in doc.get(k, []) or []:
                rows.append((kind, r))
    else:
        rows = [(kind_hint, r) for r in doc]
    out = []
    for kind, r in rows:
        d = norm_key(r)
        sym = g(d, "symbol", "sym")
        if not sym:
            continue
        qty = num(g(d, "quantity_traded", "qty", "quantity"))
        px = num(g(d, "trade_price___wght_avg_price", "trade_price_wght_avg_price", "watp", "price",
                   "trade_price"))
        out.append({"type": kind or "deal", "date": g(d, "date", "dt"), "symbol": str(sym).upper(),
                    "client": g(d, "client_name", "clientname", "cname"), "side": str(g(d, "buy_sell", "buysell",
                                                                                     "buy___sell") or "").upper(),
                    "qty": qty, "price": px, "value_cr": round(qty * px / 1e7, 2) if qty and px else None})
    return out


def parse_pit(path_or_doc):
    doc = path_or_doc
    if isinstance(doc, str) and os.path.exists(doc):
        raw = open(doc, encoding="utf-8-sig").read()
        doc = m.json.loads(raw) if raw.lstrip().startswith(("{", "[")) else list(csv.DictReader(io.StringIO(raw)))
    if isinstance(doc, dict):
        doc = doc.get("data", [])
    out = []
    for r in doc:
        d = norm_key(r)
        sym = g(d, "symbol")
        if not sym:
            continue
        qty = num(g(d, "secacq", "no_of_securities_(acquired_displosed)", "no_of_securities"))
        val = num(g(d, "secval", "value_of_security_(acquired_displosed)", "value"))
        out.append({"type": "insider", "date": g(d, "date", "intim_dt", "acqfromdt", "broadcast_date_time"),
                    "symbol": str(sym).upper(), "client": g(d, "acqname", "name_of_the_acquirer_disposer"),
                    "category": g(d, "personcategory", "category_of_person"),
                    "side": str(g(d, "tdpdesc", "acqmode", "transaction_type", "mode_of_acquisition") or "").upper(),
                    "qty": qty, "value_cr": round(val / 1e7, 2) if val else None})
    return out


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--deals", action="append", default=[])
    a.add_argument("--insider", action="append", default=[])
    a.add_argument("--online", action="store_true")
    a.add_argument("--symbols")
    a.add_argument("--all", action="store_true", help="show every symbol and items already seen")
    a.add_argument("--json", action="store_true")
    args = a.parse_args(argv)
    items, errors = [], []
    for f in args.deals:
        items += parse_deals(f)
    for f in args.insider:
        items += parse_pit(f)
    if args.online:
        try:
            items += parse_deals(nse_get("/api/snapshot-capital-market-largedeal"))
        except Exception as e:
            errors.append("NSE large deals: %s" % e)
    watch = set()
    if args.symbols:
        watch = {s.strip().upper() for s in args.symbols.split(",")}
    else:
        wl = m.read_json(m.tpath("watchlist.json"), {}) or {}
        watch = {i["symbol"] for i in wl.get("items", [])}
        port = m.read_json(m.tpath("portfolio.json"), {}) or {}
        watch |= {k.split("-")[0].upper() for k in (port.get("positions") or {})}
        watch |= set((m.load_config().get("holdings") or []))
    st = m.read_json(m.tpath("state", "deals.json"), {"seen": []}) or {"seen": []}
    seen = set(st["seen"])
    out = []
    for it in items:
        h = hashlib.sha1(m.json.dumps(it, sort_keys=True).encode()).hexdigest()[:12]
        if not args.all and (h in seen or (watch and it["symbol"] not in watch)):
            continue
        it["id"] = h
        out.append(it)
        seen.add(h)
    st["seen"] = list(seen)[-5000:]
    m.write_json(m.tpath("state", "deals.json"), st)
    net = {}
    for it in out:
        s = net.setdefault(it["symbol"], {"buy_cr": 0, "sell_cr": 0})
        v = it.get("value_cr") or 0
        if it["side"].startswith(("B", "ACQ", "MARKET PURCHASE")) or "BUY" in it["side"] or "ACQUI" in it["side"]:
            s["buy_cr"] += v
        else:
            s["sell_cr"] += v
    if args.json:
        print(m.json.dumps({"items": out, "net": net, "errors": errors}, indent=2))
        return 0
    if not out:
        print("No new deals or insider filings%s." % (" for %s" % ", ".join(sorted(watch)) if watch else ""))
    for it in sorted(out, key=lambda x: (x["symbol"], str(x["date"]))):
        print("%-7s %-11s %-12s %-6s %s%s qty %s @ %s = %s cr" % (
            it["type"].upper(), it["date"], it["symbol"], (it["side"] or "?")[:6], it.get("client") or "?",
            " (%s)" % it["category"] if it.get("category") else "", it.get("qty"), it.get("price", "-"),
            it.get("value_cr")))
    for s, v in net.items():
        if v["buy_cr"] or v["sell_cr"]:
            print("  %s net: bought %.2f cr, sold %.2f cr" % (s, v["buy_cr"], v["sell_cr"]))
    for e in errors:
        print("  could not fetch " + e + " -> download the CSV from nseindia.com (Market Data > Large Deals)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
