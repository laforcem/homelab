"""Run: python3 -m unittest test_simplefin_bridge (from this directory)."""
import http.client
import importlib.util
import json
import pathlib
import threading
import unittest
from decimal import Decimal

spec = importlib.util.spec_from_file_location(
    "bridge", pathlib.Path(__file__).with_name("simplefin-bridge.py"))
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

CFG = {
    "simplefin_url": "https://u:p@sf.example/simplefin",
    "client_id": "cid", "secret": "sec", "since": "2026-12-01",
    "item": {"access_token": "tok", "name": "My Bank", "domain": "bank.example"},
}


def tx(i, date="2026-12-05", amount="12.5", name="Shop", merchant=None, pending=False, acct="a1"):
    return {"transaction_id": f"t{i}", "account_id": acct, "date": date,
            "amount": Decimal(amount), "name": name, "merchant_name": merchant,
            "pending": pending}


class FakeNet:
    def __init__(self, txs=(), upstream=None, plaid_error=None, upstream_error=None):
        self.txs, self.calls = list(txs), []
        self.upstream = upstream or {"errors": [], "accounts": [
            {"id": "ACT-1", "org": {"name": "Card Co"}, "balance": "-1.10", "transactions": []}]}
        self.plaid_error, self.upstream_error = plaid_error, upstream_error

    def __call__(self, url, headers, body=None):
        self.calls.append((url, headers, body))
        if "sf.example" in url:
            if self.upstream_error:
                raise self.upstream_error
            return json.loads(json.dumps(self.upstream))
        if self.plaid_error:
            raise self.plaid_error
        accounts = [
            {"account_id": "a1", "name": "CHECKING", "balances": {"current": Decimal("100.5"), "available": Decimal("90"), "iso_currency_code": "USD"}},
            {"account_id": "a2", "name": "SAVINGS", "balances": {"current": Decimal("5"), "available": None, "iso_currency_code": "USD"}}]
        if url.endswith("/accounts/get"):
            return {"accounts": accounts}
        o, n = body["options"]["offset"], body["options"]["count"]
        rows = [t for t in self.txs if body["start_date"] <= t["date"] <= body["end_date"]]
        return {"accounts": accounts, "transactions": rows[o:o + n], "total_transactions": len(rows)}


def run(net, query):
    return bridge.account_set(CFG, query, fetch=net, log=lambda *_: None)


START = [("start-date", "1790000000"), ("end-date", "1798761600"), ("pending", "1")]


class Merge(unittest.TestCase):
    def test_lists_both_sources(self):
        out = run(FakeNet(), [("balances-only", "1")])
        self.assertEqual([a["id"] for a in out["accounts"]], ["ACT-1", "PLD-a1", "PLD-a2"])
        self.assertEqual(out["accounts"][1]["balance"], "100.50")
        self.assertEqual(out["accounts"][1]["org"]["name"], "My Bank")
        self.assertEqual(out["errors"], [])

    def test_simplefin_accounts_pass_through_unchanged(self):
        net = FakeNet()
        out = run(net, START)
        self.assertEqual(out["accounts"][0], net.upstream["accounts"][0])

    def test_only_asks_simplefin_for_its_own_accounts(self):
        net = FakeNet()
        run(net, START + [("account", "ACT-1"), ("account", "PLD-a1")])
        sf = [u for u, _, _ in net.calls if "sf.example" in u][0]
        self.assertIn("account=ACT-1", sf)
        self.assertNotIn("PLD", sf)
        self.assertIn("pending=1", sf)
        self.assertNotIn("u:p@", sf)

    def test_single_source_requests_skip_the_other(self):
        net = FakeNet()
        out = run(net, START + [("account", "PLD-a1")])
        self.assertFalse([u for u, _, _ in net.calls if "sf.example" in u])
        self.assertEqual([a["id"] for a in out["accounts"]], ["PLD-a1"])
        net = FakeNet()
        run(net, START + [("account", "ACT-1")])
        self.assertFalse([u for u, _, _ in net.calls if "plaid" in u])


class Transactions(unittest.TestCase):
    def test_sign_flip_and_noon_utc(self):
        out = run(FakeNet([tx(1), tx(2, amount="-1234.56")]), START + [("account", "PLD-a1")])
        a, b = out["accounts"][0]["transactions"]
        self.assertEqual((a["amount"], b["amount"]), ("-12.50", "1234.56"))
        self.assertEqual(a["posted"], 1796472000)  # 2026-12-05T12:00Z
        self.assertEqual(a["id"], "t1")

    def test_never_returns_anything_before_the_floor(self):
        out = run(FakeNet([tx(1, date="2026-11-30"), tx(2, date="2026-12-01")]), START + [("account", "PLD-a1")])
        self.assertEqual([t["id"] for t in out["accounts"][0]["transactions"]], ["t2"])

    def test_pending_is_skipped(self):
        out = run(FakeNet([tx(1, pending=True)]), START + [("account", "PLD-a1")])
        self.assertEqual(out["accounts"][0]["transactions"], [])

    def test_pages_until_done(self):
        out = run(FakeNet([tx(i) for i in range(1203)]), START + [("account", "PLD-a1")])
        self.assertEqual(len({t["id"] for t in out["accounts"][0]["transactions"]}), 1203)

    def test_transactions_stay_with_their_account(self):
        out = run(FakeNet([tx(1), tx(2, acct="a2")]), START)
        got = {a["id"]: [t["id"] for t in a["transactions"]] for a in out["accounts"]}
        self.assertEqual((got["PLD-a1"], got["PLD-a2"]), (["t1"], ["t2"]))


class Failures(unittest.TestCase):
    """Actual matches 'Connection to <org> may need attention' to the account's org."""

    def test_plaid_down_leaves_simplefin_working(self):
        out = run(FakeNet(plaid_error=bridge.SourceError("ITEM_LOGIN_REQUIRED")),
                  START + [("account", "ACT-1"), ("account", "PLD-a1")])
        self.assertEqual(out["accounts"][0]["id"], "ACT-1")
        self.assertEqual(out["accounts"][1]["id"], "PLD-a1")
        self.assertEqual(out["errors"], ["Connection to My Bank may need attention (ITEM_LOGIN_REQUIRED)"])
        self.assertEqual(out["accounts"][1]["org"]["name"], "My Bank")

    def test_simplefin_down_leaves_plaid_working(self):
        out = run(FakeNet([tx(1)], upstream_error=bridge.SourceError("HTTP 500")),
                  START + [("account", "ACT-1"), ("account", "PLD-a1")])
        by = {a["id"]: a for a in out["accounts"]}
        self.assertEqual(len(by["PLD-a1"]["transactions"]), 1)
        self.assertTrue(out["errors"][0].startswith("Connection to " + by["ACT-1"]["org"]["name"] + " may need attention"))

    def test_plaid_only_request_is_flagged_not_dropped(self):
        out = run(FakeNet(plaid_error=bridge.SourceError("x")), START + [("account", "PLD-a1")])
        self.assertEqual([a["id"] for a in out["accounts"]], ["PLD-a1"])
        self.assertEqual(len(out["errors"]), 1)

    def test_listing_with_both_down_is_an_error(self):
        with self.assertRaises(bridge.SourceError):
            run(FakeNet(plaid_error=bridge.SourceError("x"), upstream_error=bridge.SourceError("y")), START)


class Http(unittest.TestCase):
    def test_answers_http_1_1_and_requires_login(self):
        """The blackbox probe rejects HTTP/1.0."""
        bridge.Handler.auth = b"Basic right"
        server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        conn = http.client.HTTPConnection(*server.server_address, timeout=5)
        try:
            for path, status in [("/healthz", 200), ("/simplefin/accounts", 403)]:
                conn.request("GET", path)
                res = conn.getresponse()
                res.read()
                self.assertEqual((res.status, res.version), (status, 11))
        finally:
            conn.close()
            server.shutdown()
            server.server_close()


class Payees(unittest.TestCase):
    def test_names(self):
        for name, merchant, want in [
            ("Store Gas", "Store", "Store Gas"),
            ("ACME WIDGETS TYPE: PAYROLL CO: ACME WIDGETS", None, "Acme Widgets"),
            ("Pwp Example* C Type: Proxy CO: Pwp Example* C Name: A B", "Example", "Example"),
            ("Record Shop 1 Main St Date XX 5815 Card 01 #0000", "Record Shop", "Record Shop"),
            ("DIVIDEND APY Earned 1.60% 11/01/26 to 11/30/26", None, "Dividend"),
            ("Check # 101", None, "Check #101"),
            ("Payment to Card Bank", None, "Payment to Card Bank"),
            ("Payment to Other Bank", "Other Brand", "Payment to Other Bank"),
            ("Payment to City Utilities", "City Utilities", "City Utilities"),
            ("", None, "Unknown"),
        ]:
            self.assertEqual(bridge.payee(name, merchant), want)


if __name__ == "__main__":
    unittest.main()
