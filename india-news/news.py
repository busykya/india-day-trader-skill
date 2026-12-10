#!/usr/bin/env python3
"""News Monitor (India): tags what moves a stock and shows only what is new.

  python3 news.py --input headlines.json            # [{title, time, source, symbol, url}]
  python3 news.py --tickers TCS,ETERNAL --hours 12  # Google News RSS (en-IN), if reachable
  python3 news.py --input h.json --all              # include items already seen

Headlines come from: the INDmoney connector (get_indian_stocks_details with
segments=["news"]), Claude's web search, or Google News when reachable. Each
item is tagged (results, order win, deal, block/bulk, rating, SEBI, RBI,
promoter, pledge, fund raise, management, F&O ban, dividend/split/bonus,
crude/rupee/Fed/GIFT macro) and rated HIGH/MED/LOW, newest first, IST times,
de-duplicated across runs in trader/state/news.json.
"""
import argparse
import datetime as dt
import email.utils
import hashlib
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [_here, os.path.join(_here, "..", "common")]  # own copy first, repo's common/ second
import india_market as m  # noqa: E402

TAGS = [
    ("results", r"\b(q[1-4]|quarter(ly)?|results?|earnings|profit|revenue|ebitda|margin|beats?|miss(es)?)\b", 3),
    ("order win", r"\b(order|contract|bags|wins|l1 bidder|loi)\b", 2),
    ("deal / M&A", r"\b(acquir\w*|merger|stake|takeover|demerger|buyout|jv|joint venture)\b", 3),
    ("block/bulk deal", r"\b(block deal|bulk deal|large trade|offloads?|stake sale|ofs)\b", 3),
    ("rating / target", r"\b(upgrade|downgrade|target price|buy rating|sell rating|overweight|underweight|"
                        r"brokerage|jefferies|morgan stanley|goldman|clsa|nomura|motilal|kotak)\b", 2),
    ("SEBI / regulatory", r"\b(sebi|penalty|probe|ban|show.?cause|nclt|ed raid|income tax|gst notice|regulat\w*)\b", 3),
    ("RBI / policy", r"\b(rbi|repo|mpc|monetary policy|crr|budget)\b", 2),
    ("promoter / pledge", r"\b(promoter|pledge|insider)\b", 2),
    ("fund raise", r"\b(qip|rights issue|fund ?rais\w*|ncd|preferential|ipo)\b", 2),
    ("management", r"\b(ceo|cfo|md|resign\w*|appoint\w*|steps down)\b", 2),
    ("F&O ban", r"\bf&o ban|ban period|mwpl\b", 3),
    ("corporate action", r"\b(dividend|split|bonus|buyback|record date)\b", 1),
    ("macro", r"\b(fed|crude|brent|rupee|dollar|gift nifty|fii|dii|tariff|inflation|cpi|gdp)\b", 1),
]


def tag(title):
    t = title.lower()
    tags, score = [], 0
    for name, rx, w in TAGS:
        if re.search(rx, t):
            tags.append(name)
            score = max(score, w)
    neg = bool(re.search(r"\b(falls?|slumps?|plunges?|crash\w*|down|cut|loss|miss|weak|probe|penalty|resign)", t))
    pos = bool(re.search(r"\b(jumps?|surges?|soars?|rall\w*|up|beats?|record|wins?|upgrade|strong)", t))
    tone = "negative" if neg and not pos else ("positive" if pos and not neg else "mixed")
    return tags, {3: "HIGH", 2: "MED", 1: "LOW", 0: "LOW"}[score], tone


def fetch_google(sym, hours):
    q = urllib.parse.quote('"%s" share OR stock when:%dh' % (sym, max(1, hours)))
    url = "https://news.google.com/rss/search?q=%s&hl=en-IN&gl=IN&ceid=IN:en" % q
    req = urllib.request.Request(url, headers={"User-Agent": m.UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        root = ET.fromstring(r.read())
    out = []
    for it in root.iter("item"):
        pub = it.findtext("pubDate")
        t = email.utils.parsedate_to_datetime(pub).astimezone(m.IST) if pub else None
        out.append({"title": it.findtext("title"), "time": t.isoformat() if t else None,
                    "source": (it.find("source").text if it.find("source") is not None else "Google News"),
                    "url": it.findtext("link"), "symbol": sym})
    return out


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--input")
    a.add_argument("--tickers")
    a.add_argument("--hours", type=int, default=24)
    a.add_argument("--all", action="store_true")
    a.add_argument("--now")
    a.add_argument("--json", action="store_true")
    args = a.parse_args(argv)
    now = m.now_ist(args.now)
    items = []
    if args.input:
        doc = m.read_json(args.input, [])
        items = doc if isinstance(doc, list) else doc.get("items", doc.get("news", []))
    tickers = [t.strip().upper() for t in (args.tickers or "").split(",") if t.strip()]
    if not tickers and not args.input:
        wl = m.read_json(m.tpath("watchlist.json"), {}) or {}
        tickers = [i["symbol"] for i in wl.get("items", [])][:10]
    errors = []
    for t in tickers:
        if args.input:
            break
        try:
            items += fetch_google(t, args.hours)
        except Exception as e:
            errors.append("%s: %s (use the INDmoney news segment or web search, then --input)" % (t, e))
    st = m.read_json(m.tpath("state", "news.json"), {"seen": []}) or {"seen": []}
    seen = set(st["seen"])
    out = []
    cutoff = now - dt.timedelta(hours=args.hours)
    for it in items:
        title = (it.get("title") or it.get("headline") or "").strip()
        if not title:
            continue
        h = hashlib.sha1(re.sub(r"\W+", " ", title.lower()).strip().encode()).hexdigest()[:12]
        if h in seen and not args.all:
            continue
        t = None
        if it.get("time"):
            try:
                t = m._parse_time(it["time"])
            except ValueError:
                t = None
        if t and t < cutoff:
            continue
        tags, level, tone = tag(title)
        out.append({"id": h, "symbol": it.get("symbol"), "title": title, "time": t.strftime("%d %b %H:%M") if t else "",
                    "sort": t.isoformat() if t else "", "source": it.get("source"), "url": it.get("url"),
                    "tags": tags, "level": level, "tone": tone})
        seen.add(h)
    out.sort(key=lambda x: x["sort"], reverse=True)
    st["seen"] = list(seen)[-3000:]
    m.write_json(m.tpath("state", "news.json"), st)
    if args.json:
        print(m.json.dumps({"items": out, "errors": errors}, indent=2))
        return 0
    if not out:
        print("No new headlines.")
    for x in out:
        print("%-4s %-10s %s IST  %s  [%s; %s]  %s" % (x["level"], x["symbol"] or "-", x["time"] or "--", x["title"],
                                                     ", ".join(x["tags"]) or "general", x["tone"], x["source"] or ""))
    for e in errors:
        print("  could not fetch " + e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
