#!/usr/bin/env python3
"""Offline end-to-end tests: python3 -m unittest discover -s tests -v"""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "common"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import india_market as m  # noqa: E402
import make_fixtures as fx  # noqa: E402


def run(skill, script, *args, cwd):
    p = subprocess.run([sys.executable, os.path.join(ROOT, skill, script)] + list(args), cwd=cwd,
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


class Calendar(unittest.TestCase):
    def test_expiries_dec_2026(self):
        d = dt.date(2026, 12, 10)
        self.assertEqual(m.expiries("NIFTY", d, 1)[0], dt.date(2026, 12, 15))
        self.assertEqual(m.expiries("SENSEX", d, 1)[0], dt.date(2026, 12, 10))
        self.assertEqual(m.expiries("BANKNIFTY", d, 2), [dt.date(2026, 12, 29), dt.date(2027, 1, 25)])

    def test_sessions(self):
        self.assertIsNone(m.session(dt.date(2026, 12, 25)))
        s = m.session(dt.date(2026, 12, 10), "MCX")
        self.assertEqual(s[1].strftime("%H:%M"), "23:55")
        s = m.session(dt.date(2026, 7, 10), "MCX")
        self.assertEqual(s[1].strftime("%H:%M"), "23:30")
        s = m.session(dt.date(2026, 11, 24), "MCX")          # NSE holiday: MCX evening only
        self.assertEqual(s[0].strftime("%H:%M"), "17:00")

    def test_cpr_matches_sensex_9_dec(self):
        c = m.cpr(84925.69, 84222.16, 84512.45)
        self.assertEqual((c["pivot"], c["r1"], c["s1"]), (84553.43, 84884.71, 84181.18))

    def test_inr(self):
        self.assertEqual(m.inr(1234567.8), "₹12,34,568")


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        fdir = os.path.join(self.tmp, "fx")
        os.makedirs(fdir)
        b = fx.make_bars()
        self.bars = os.path.join(fdir, "NIFTY-5m.json")
        json.dump(b, open(self.bars, "w"))
        spot = [x for x in m.parse_candles(b) if x["t"].date() == dt.date(2026, 12, 10)][13]["c"]
        self.chain = os.path.join(fdir, "chain.json")
        json.dump(fx.make_chain(spot), open(self.chain, "w"))

    def test_full_chain_paper(self):
        T = self.tmp
        rc, out = run("india-entry", "entry.py", "check", "NIFTY", "--input", self.bars, "--now", "2026-12-10 10:00",
                      "--write", cwd=T)
        self.assertEqual(rc, 0, out)
        self.assertIn("TRIGGERED", out)
        rc, out = run("india-exit", "exit.py", "plan", "--chain", self.chain, "--now", "2026-12-10 10:00", "--write",
                      cwd=T)
        self.assertEqual(rc, 0, out)
        rc, out = run("india-timemachine", "timemachine.py", "run", "--input", self.bars, "--now", "2026-12-10 10:00",
                      "--paths", "2000", cwd=T)
        self.assertEqual(rc, 0, out)
        self.assertIn("target first", out)
        rc, out = run("india-budget", "size.py", "--now", "2026-12-10 10:00", "--write", cwd=T)
        self.assertEqual(rc, 0, out)
        order = json.load(open(os.path.join(T, "trader", "orders.json")))["orders"][0]
        self.assertLessEqual(order["max_loss"], 1500)
        self.assertEqual(order["quantity"] % 65, 0)
        rc, out = run("india-risk", "check.py", "--now", "2026-12-10 10:05", cwd=T)
        self.assertEqual(rc, 0, out)
        rc, out = run("india-broker", "ticket.py", "--now", "2026-12-10 10:06", "approve", "--index", "1",
                      "--reply", "yes to all", cwd=T)
        self.assertNotEqual(rc, 0)
        rc, out = run("india-broker", "ticket.py", "--now", "2026-12-10 10:06", "approve", "--index", "1",
                      "--reply", "yes", cwd=T)
        self.assertEqual(rc, 0, out)
        rc, out = run("india-broker", "ticket.py", "--now", "2026-12-10 10:07", "paper", "--index", "1", "--fill",
                      str(order["limit_price"]), cwd=T)
        self.assertEqual(rc, 0, out)
        rc, out = run("india-risk", "check.py", "--now", "2026-12-10 10:08", cwd=T)
        self.assertIn("already placed", out)

    def test_risk_blocks_after_window(self):
        T = self.tmp
        run("india-entry", "entry.py", "check", "NIFTY", "--input", self.bars, "--now", "2026-12-10 10:00", "--write",
            cwd=T)
        run("india-exit", "exit.py", "plan", "--chain", self.chain, "--now", "2026-12-10 10:00", "--write", cwd=T)
        run("india-budget", "size.py", "--now", "2026-12-10 10:00", "--write", cwd=T)
        rc, out = run("india-risk", "check.py", "--now", "2026-12-10 15:00", cwd=T)
        self.assertNotEqual(rc, 0)
        self.assertIn("entry window", out)

    def test_budget_refuses_tiny_max_loss(self):
        T = self.tmp
        run("india-entry", "entry.py", "check", "NIFTY", "--input", self.bars, "--now", "2026-12-10 10:00", "--write",
            cwd=T)
        run("india-exit", "exit.py", "plan", "--chain", self.chain, "--now", "2026-12-10 10:00", "--write", cwd=T)
        rc, out = run("india-budget", "size.py", "--now", "2026-12-10 10:00", "--max-loss", "100", cwd=T)
        self.assertEqual(rc, 2)
        self.assertIn("REFUSED", out)

    def test_alerts_ring_once(self):
        T = self.tmp
        run("india-alerts", "alerts.py", "add", "--symbol", "NIFTY", "--above", "26000", cwd=T)
        q = os.path.join(T, "q.json")
        json.dump({"NIFTY": 26010}, open(q, "w"))
        rc, out = run("india-alerts", "alerts.py", "--now", "2026-12-10 10:00", "check", "--quotes", q, cwd=T)
        self.assertIn("ALERT", out)
        rc, out = run("india-alerts", "alerts.py", "--now", "2026-12-10 10:05", "check", "--quotes", q, cwd=T)
        self.assertNotIn("ALERT", out)

    def test_scanner_oi(self):
        rc, out = run("india-scanner", "scan.py", "oi", "--chain", self.chain, cwd=self.tmp)
        self.assertEqual(rc, 0, out)
        self.assertIn("call wall", out)


if __name__ == "__main__":
    unittest.main()
