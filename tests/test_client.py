"""Offline tests: a small fake of the Neckrez API runs in a thread on 127.0.0.1."""

import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import neckrez  # noqa: E402
from neckrez import (AuthenticationError, InsufficientFundsError, Neckrez, NeckrezError, NotFoundError,  # noqa: E402
                     PermissionDeniedError, RateLimitError, WaitTimeout)

KEY = "nek_test"

CATALOG = {
    "plans": [
        {"id": "ion", "provider": "vultr", "product": "vps", "price_month": 12.0, "available": True, "locations": ["AMS", "FRA"]},
        {"id": "quark", "provider": "vultr", "product": "vps", "price_month": 6.0, "available": True, "locations": ["AMS"]},
        {"id": "gpu-a16", "provider": "vultr", "product": "gpu", "price_month": 480.0, "available": False, "locations": ["FRA"]},
        {"id": "quark", "provider": "ncloud", "price_month": 9.5, "available": True, "locations": ["AMS"]},
    ],
    "locations": [{"code": "AMS", "provider": "vultr"}, {"code": "AMS", "provider": "ncloud"}],
    "os_images": [{"id": "ubuntu", "provider": "vultr", "versions": ["Ubuntu 24.04 LTS x64", "Ubuntu 22.04 LTS x64"]}],
}


class Fake:
    def __init__(self):
        self.servers = {}
        self.calls = []
        self.fail_429 = 0
        self.status_sequence = []

    def handle(self, method, path, query, body, headers):
        self.calls.append((method, path, body))
        if path == "/api/meta":
            return 200, CATALOG, {}
        if headers.get("Authorization") != "Bearer " + KEY:
            return 401, {"detail": "Invalid API key"}, {}
        if self.fail_429:
            self.fail_429 -= 1
            return 429, {"detail": "slow down"}, {"Retry-After": "0"}
        if path == "/api/v1/servers" and method == "GET":
            return 200, {"servers": list(self.servers.values())}, {}
        if path == "/api/v1/servers" and method == "POST":
            if body["plan_id"] == "expensive":
                return 402, {"detail": "Not enough balance"}, {}
            s = {"id": "srv" + str(len(self.servers) + 1), "name": body["name"], "status": "installing", "ip": "",
                 "provider": body["provider"], "_body": body}
            self.servers[s["id"]] = s
            return 200, s, {}
        if path == "/api/v1/servers/bulk":
            t = body["template"]
            created = []
            for i in range(1, body["count"] + 1):
                s = {"id": "b" + str(i), "name": t["name"] + "-" + str(i), "status": "running", "ip": "10.0.0." + str(i)}
                self.servers[s["id"]] = s
                created.append(s)
            created.pop()  # the last one "fails"
            return 207, {"ok": False, "created": created, "failed": [{"name": t["name"] + "-" + str(body["count"]), "error": "capacity"}]}, {}
        if path.startswith("/api/v1/servers/"):
            parts = path.split("/")
            sid = parts[4]
            s = self.servers.get(sid)
            if not s:
                return 404, {"detail": "Server not found"}, {}
            action = parts[5] if len(parts) > 5 else None
            if method == "GET" and not action:
                if self.status_sequence:
                    s["status"] = self.status_sequence.pop(0)
                    if s["status"] == "running":
                        s["ip"] = "203.0.113.7"
                return 200, s, {}
            if method == "PATCH":
                s["name"] = body["name"]
                return 200, s, {}
            if method == "DELETE":
                del self.servers[sid]
                return 200, {"ok": True}, {}
            if action == "stop":
                s["status"] = "stopped"
                return 200, s, {}
            if action == "root-password":
                return 200, {"login": "root", "password": body.get("password") or "generated-pass"}, {}
            if action == "swap-ip":
                return 403, {"detail": "Key lacks permission"}, {"X-Required-Scope": "deploy"}
        if path == "/api/v1/billing":
            return 200, {"balance": 42.5, "transactions": [{"id": "t1", "amount": 20}]}, {}
        if path == "/api/v1/billing/currencies":
            out = {"min_usd": 15, "vat_pct": 0, "currencies": [{"id": "btc"}]}
            if query.get("currency"):
                out["currency"] = {"id": query["currency"], "min_usd": 15}
            return 200, out, {}
        if path == "/api/v1/billing/deposit":
            return 200, {"deposit": {"id": "d1", "status": "pending", "address": "bc1q...", "currency": body["currency"],
                                     "amount_usd": body["amount_usd"]}}, {}
        if path == "/api/v1/support" and method == "POST":
            return 200, {"chat": {"id": "c"}, "messages": [{"text": body["message"]}]}, {}
        return 404, {"detail": "no route " + path}, {}


def start(fake):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _do(self):
            from urllib.parse import parse_qsl, urlsplit
            u = urlsplit(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n)) if n else None
            code, payload, extra = fake.handle(self.command, u.path, dict(parse_qsl(u.query)), body, self.headers)
            raw = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in extra.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        do_GET = do_POST = do_PATCH = do_DELETE = _do

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.fake = Fake()
        self.srv = start(self.fake)
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        self.sleeps = []
        self.client = Neckrez(KEY, base_url=self.url, _sleep=self.sleeps.append)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def test_version(self):
        self.assertRegex(neckrez.__version__, r"^\d+\.\d+\.\d+$")

    def test_catalog_needs_no_key(self):
        anon = Neckrez(base_url=self.url)
        anon._t.api_key = None
        self.assertEqual(len(anon.plans()), 4)
        self.assertEqual(self.fake.calls[-1][0:2], ("GET", "/api/meta"))

    def test_plan_filters_sorted_by_price(self):
        ids = [p["id"] for p in self.client.plans(provider="vultr", product="vps")]
        self.assertEqual(ids, ["quark", "ion"])
        self.assertEqual([p["id"] for p in self.client.plans(location="FRA", available=True)], ["ion"])
        self.assertEqual(len(self.client.plans(max_price=10)), 2)
        self.assertEqual([l["provider"] for l in self.client.locations(provider="ncloud")], ["ncloud"])

    def test_catalog_is_cached(self):
        self.client.plans()
        self.client.locations()
        self.assertEqual(sum(1 for c in self.fake.calls if c[1] == "/api/meta"), 1)

    def test_missing_key(self):
        c = Neckrez(base_url=self.url)
        c._t.api_key = None
        with self.assertRaises(NeckrezError) as e:
            c.servers.list()
        self.assertIn("NECKREZ_API_KEY", str(e.exception))

    def test_bad_key(self):
        c = Neckrez("nek_wrong", base_url=self.url)
        with self.assertRaises(AuthenticationError) as e:
            c.servers.list()
        self.assertEqual(e.exception.status, 401)

    def test_create_wait_and_os_version_matching(self):
        self.fake.status_sequence = ["installing", "running"]
        s = self.client.servers.create("web-1", plan="ion", location="AMS", os="ubuntu", os_version="24.04",
                                       ssh_key="ssh-ed25519 AAAA test", wait=True)
        self.assertEqual(s["status"], "running")
        self.assertEqual(s["ip"], "203.0.113.7")
        body = self.fake.servers[s["id"]]["_body"]
        self.assertEqual(body["os_version"], "Ubuntu 24.04 LTS x64")
        self.assertEqual(body["provider"], "vultr")
        self.assertEqual(body["ssh_key"], "ssh-ed25519 AAAA test")
        self.assertNotIn("root_password", body)  # None values are not sent
        self.assertEqual(self.sleeps, [5])

    def test_unknown_os_version(self):
        with self.assertRaises(NeckrezError) as e:
            self.client.servers.create("x", plan="ion", location="AMS", os="ubuntu", os_version="18.04")
        self.assertIn("Ubuntu 24.04 LTS x64", str(e.exception))

    def test_wait_timeout(self):
        s = self.client.servers.create("slow", plan="ion", location="AMS")
        self.fake.status_sequence = ["installing"] * 5
        with self.assertRaises(WaitTimeout):
            self.client.servers.wait(s["id"], timeout=0)

    def test_insufficient_funds(self):
        with self.assertRaises(InsufficientFundsError) as e:
            self.client.servers.create("x", plan="expensive", location="AMS")
        self.assertEqual(e.exception.status, 402)

    def test_permission_scope(self):
        s = self.client.servers.create("x", plan="ion", location="AMS")
        with self.assertRaises(PermissionDeniedError) as e:
            self.client.servers.swap_ip(s["id"])
        self.assertEqual(e.exception.required_scope, "deploy")
        self.assertIn("deploy", str(e.exception))

    def test_not_found(self):
        with self.assertRaises(NotFoundError):
            self.client.servers.get("nope")

    def test_rename_stop_delete_find(self):
        s = self.client.servers.create("old", plan="ion", location="AMS")
        self.assertEqual(self.client.servers.rename(s["id"], "new")["name"], "new")
        self.assertEqual(self.client.servers.find("new")["id"], s["id"])
        self.assertIsNone(self.client.servers.find("old"))
        self.assertEqual(self.client.servers.stop(s["id"])["status"], "stopped")
        self.assertIsNone(self.client.servers.delete(s["id"]))
        self.assertEqual(self.client.servers.list(), [])

    def test_reset_password(self):
        s = self.client.servers.create("x", plan="ion", location="AMS")
        self.assertEqual(self.client.servers.reset_password(s["id"])["password"], "generated-pass")
        self.assertEqual(self.client.servers.reset_password(s["id"], password="Correct-Horse-9")["password"],
                         "Correct-Horse-9")

    def test_bulk_partial(self):
        res = self.client.servers.create_many("worker", 3, plan="quark", location="AMS")
        self.assertFalse(res["ok"])
        self.assertEqual([s["name"] for s in res["created"]], ["worker-1", "worker-2"])
        self.assertEqual(res["failed"][0]["error"], "capacity")
        with self.assertRaises(TypeError):
            self.client.servers.create_many("w", 2, plan="quark", location="AMS", colour="red")

    def test_retry_on_429(self):
        self.fake.fail_429 = 2
        self.assertEqual(self.client.billing.balance(), 42.5)
        self.assertEqual(self.sleeps, [0.0, 0.0])

    def test_gives_up_after_retries(self):
        self.fake.fail_429 = 10
        with self.assertRaises(RateLimitError):
            self.client.billing.get()
        self.assertEqual(len(self.sleeps), 3)

    def test_billing(self):
        self.assertEqual(self.client.billing.transactions()[0]["id"], "t1")
        self.assertEqual(self.client.billing.currencies("btc")["currency"]["id"], "btc")
        self.assertNotIn("currency", self.client.billing.currencies())
        d = self.client.billing.deposit(20, "usdtbsc")
        self.assertEqual((d["id"], d["currency"], d["amount_usd"]), ("d1", "usdtbsc", 20))

    def test_support(self):
        self.assertEqual(self.client.support.send("hello")[0]["text"], "hello")

    def test_user_agent_and_env(self):
        os.environ["NECKREZ_API_KEY"] = KEY
        os.environ["NECKREZ_API_URL"] = self.url
        try:
            c = Neckrez()
            self.assertEqual(c.billing.balance(), 42.5)
            self.assertTrue(c._t.user_agent.startswith("neckrez-python/"))
        finally:
            del os.environ["NECKREZ_API_KEY"]
            del os.environ["NECKREZ_API_URL"]


if __name__ == "__main__":
    unittest.main()
