"""The Neckrez API client. Standard library only (urllib), Python 3.8+."""

from __future__ import annotations

import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, cast

from ._errors import APIConnectionError, NeckrezError, WaitTimeout, error_for
from ._types import (Backup, Billing, BulkResult, Credentials, Deposit, OSImage, Plan, Location, Server,
                     Transaction)
from ._version import __version__

DEFAULT_BASE_URL = "https://neckrez.tech"

_CA_BUNDLES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt")


def _tls_context() -> ssl.SSLContext:
    """The default context. A python.org build on macOS ships with no root certificates; when none are
    loaded, fall back to the system bundle. Certificate checks are never turned off."""
    ctx = ssl.create_default_context()
    if not ctx.cert_store_stats().get("x509_ca"):
        for path in _CA_BUNDLES:
            if os.path.exists(path):
                ctx.load_verify_locations(path)
                break
    return ctx


def _drop_empty(body: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in body.items() if v is not None}


class _Transport:
    def __init__(self, api_key: Optional[str], base_url: str, timeout: float, max_retries: int,
                 user_agent: Optional[str], sleep: Callable[[float], None]):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.user_agent = user_agent or ("neckrez-python/" + __version__)
        self.sleep = sleep
        self._ctx: Optional[ssl.SSLContext] = None

    def request(self, method: str, path: str, body: Any = None, query: Optional[Dict[str, Any]] = None,
                auth: bool = True) -> Any:
        url = self.base_url + path
        if query:
            q = {k: v for k, v in query.items() if v is not None}
            if q:
                url += "?" + urllib.parse.urlencode(q)
        headers = {"Accept": "application/json", "User-Agent": self.user_agent}
        if auth:
            if not self.api_key:
                raise NeckrezError("no API key: pass api_key=... or set NECKREZ_API_KEY "
                                   "(create one at https://neckrez.tech/dashboard/api-keys)")
            headers["Authorization"] = "Bearer " + self.api_key
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if url.startswith("https://") and self._ctx is None:
            self._ctx = _tls_context()

        attempt = 0
        while True:
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout, context=self._ctx) as resp:
                    raw = resp.read().decode() or "{}"
                    return json.loads(raw)
            except urllib.error.HTTPError as e:
                raw = e.read().decode(errors="replace")
                try:
                    payload = json.loads(raw) if raw else {}
                except ValueError:
                    payload = {"detail": raw[:300]}
                if e.code == 207:  # bulk create where only some servers were created
                    return payload
                if e.code in (429, 502, 503, 504) and attempt < self.max_retries:
                    retry_after = e.headers.get("Retry-After") if e.headers else None
                    try:
                        delay = float(retry_after) if retry_after else 2.0 ** (attempt + 1)
                    except ValueError:
                        delay = 2.0 ** (attempt + 1)
                    self.sleep(min(delay, 60.0))
                    attempt += 1
                    continue
                scope = e.headers.get("X-Required-Scope") if e.headers else None
                raise error_for(e.code, payload, scope) from None
            except urllib.error.URLError as e:
                raise APIConnectionError("cannot reach " + self.base_url + ": " + str(e.reason)) from None
            except (TimeoutError, OSError) as e:
                raise APIConnectionError("cannot reach " + self.base_url + ": " + str(e)) from None


class Servers:
    """`client.servers`: create, list and manage servers."""

    def __init__(self, t: _Transport, catalog: Callable[[], Dict[str, Any]]):
        self._t = t
        self._catalog = catalog

    def list(self) -> List[Server]:
        """All servers of the account, newest first."""
        return cast(List[Server], self._t.request("GET", "/api/v1/servers").get("servers", []))

    def get(self, server_id: str) -> Server:
        """One server with its current status, addresses and plan."""
        return cast(Server, self._t.request("GET", "/api/v1/servers/" + _q(server_id)))

    def find(self, name: str) -> Optional[Server]:
        """The server with exactly this name, or None."""
        for s in self.list():
            if s.get("name") == name:
                return s
        return None

    def _body(self, name: str, plan: str, location: str, provider: str, os: str, os_version: str, app: str,
              ssh_key: Optional[str], root_password: Optional[str], cloud_init: Optional[str], backups: bool,
              ddos: bool, billing: str, firewall: bool) -> Dict[str, Any]:
        return _drop_empty({
            "name": name, "plan_id": plan, "location_code": location, "provider": provider,
            "os_id": os, "os_version": self._match_version(provider, os, os_version), "app_id": app,
            "ssh_key": ssh_key, "root_password": root_password, "cloud_init": cloud_init,
            "addon_auto_backups": backups, "addon_ddos": ddos, "billing": billing, "firewall": firewall,
        })

    def _match_version(self, provider: str, os_id: str, wanted: str) -> str:
        """Accept a loose version ("24.04") and return the catalogue's exact string ("Ubuntu 24.04 LTS x64")."""
        if not wanted or not os_id:
            return wanted or ""
        for image in self._catalog().get("os_images", []):
            if image.get("id") == os_id and image.get("provider") == provider:
                versions = image.get("versions") or []
                if wanted in versions:
                    return wanted
                for v in versions:
                    if wanted.lower() in v.lower():
                        return v
                raise NeckrezError("no " + os_id + " version matching '" + wanted + "' on " + provider +
                                   "; available: " + ", ".join(versions))
        return wanted

    def create(self, name: str, plan: str, location: str, *, provider: str = "vultr", os: str = "",
               os_version: str = "", app: str = "", ssh_key: Optional[str] = None,
               root_password: Optional[str] = None, cloud_init: Optional[str] = None, backups: bool = False,
               ddos: bool = False, billing: str = "hourly", firewall: bool = True, wait: bool = False,
               timeout: float = 900) -> Server:
        """Create a server. The first hour is charged from the balance.

        `plan`, `location`, `os` and `app` are ids from `client.plans()`, `client.locations()`,
        `client.os_images()` and the catalogue. `os_version` may be loose ("24.04"). Pass an SSH public
        key in `ssh_key`, a password in `root_password`, or neither: a random password is set and shown on
        the server page in the dashboard.
        With `wait=True` the call returns once the server is running.
        """
        body = self._body(name, plan, location, provider, os, os_version, app, ssh_key, root_password,
                          cloud_init, backups, ddos, billing, firewall)
        server = cast(Server, self._t.request("POST", "/api/v1/servers", body))
        if wait:
            server = self.wait(server["id"], timeout=timeout)
        return server

    def create_many(self, name: str, count: int, plan: str, location: str, **options: Any) -> BulkResult:
        """Up to 10 copies named `<name>-1`, `<name>-2`, ... Best effort: check `failed` in the result."""
        wait = options.pop("wait", False)
        timeout = options.pop("timeout", 900)
        defaults = dict(provider="vultr", os="", os_version="", app="", ssh_key=None, root_password=None,
                        cloud_init=None, backups=False, ddos=False, billing="hourly", firewall=True)
        unknown = set(options) - set(defaults)
        if unknown:
            raise TypeError("unknown option(s): " + ", ".join(sorted(unknown)))
        defaults.update(options)
        template = self._body(name, plan, location, **defaults)  # type: ignore[arg-type]
        res = cast(BulkResult, self._t.request("POST", "/api/v1/servers/bulk", {"count": count, "template": template}))
        if wait:
            res["created"] = [self.wait(s["id"], timeout=timeout) for s in res.get("created", [])]
        return res

    def rename(self, server_id: str, name: str) -> Server:
        """Change only the name; the server keeps running."""
        return cast(Server, self._t.request("PATCH", "/api/v1/servers/" + _q(server_id), {"name": name}))

    def start(self, server_id: str) -> Server:
        return self._action(server_id, "start")

    def stop(self, server_id: str) -> Server:
        """Power off. A stopped server is still billed while it exists."""
        return self._action(server_id, "stop")

    def reboot(self, server_id: str) -> Server:
        return self._action(server_id, "reboot")

    def swap_ip(self, server_id: str) -> Server:
        """A different public IPv4 (takes a few minutes; small fee and a cooldown)."""
        return self._action(server_id, "swap-ip")

    def reset_password(self, server_id: str, password: str = "", port: int = 22) -> Credentials:
        """New password for the login user without erasing the disk. Leave `password` empty for a random one."""
        body = {"password": password, "port": port}
        return cast(Credentials, self._t.request("POST", "/api/v1/servers/" + _q(server_id) + "/root-password", body))

    def set_auto_renew(self, server_id: str, enabled: bool) -> Server:
        """Monthly servers only: renew from the balance at the end of the month, or fall back to hourly."""
        return cast(Server, self._t.request("POST", "/api/v1/servers/" + _q(server_id) + "/auto-renew",
                                            {"enabled": enabled}))

    def delete(self, server_id: str) -> None:
        """Destroy the server. Billing stops immediately."""
        self._t.request("DELETE", "/api/v1/servers/" + _q(server_id))

    def wait(self, server_id: str, status: str = "running", timeout: float = 900, interval: float = 5) -> Server:
        """Poll until the server has `status` (default running). Raises WaitTimeout."""
        deadline = time.monotonic() + timeout
        while True:
            server = self.get(server_id)
            if server.get("status") == status:
                return server
            if time.monotonic() >= deadline:
                raise WaitTimeout("server " + server_id + " is still '" + str(server.get("status")) +
                                  "' after " + str(int(timeout)) + "s")
            self._t.sleep(interval)

    def _action(self, server_id: str, action: str) -> Server:
        return cast(Server, self._t.request("POST", "/api/v1/servers/" + _q(server_id) + "/" + action))


class Backups:
    """`client.backups`: snapshots, kept for 7 days."""

    def __init__(self, t: _Transport):
        self._t = t

    def list(self) -> List[Backup]:
        return cast(List[Backup], self._t.request("GET", "/api/v1/backups").get("backups", []))

    def create(self, server_id: str, label: str = "") -> Backup:
        """Start a snapshot (status goes from pending to available)."""
        return cast(Backup, self._t.request("POST", "/api/v1/backups", {"server_id": server_id, "label": label}))

    def restore(self, backup_id: str) -> Server:
        """Create a NEW server (new IP) from the snapshot."""
        return cast(Server, self._t.request("POST", "/api/v1/backups/" + _q(backup_id) + "/restore"))

    def delete(self, backup_id: str) -> None:
        self._t.request("DELETE", "/api/v1/backups/" + _q(backup_id))


class BillingAPI:
    """`client.billing`: balance, transactions and crypto top-ups."""

    def __init__(self, t: _Transport):
        self._t = t

    def get(self) -> Billing:
        """Balance in US dollars and the last 20 transactions."""
        return cast(Billing, self._t.request("GET", "/api/v1/billing"))

    def balance(self) -> float:
        return float(self.get().get("balance", 0))

    def transactions(self) -> List[Transaction]:
        return self.get().get("transactions", [])

    def currencies(self, currency: Optional[str] = None) -> Dict[str, Any]:
        """Coins you can top up with, the minimum in dollars and the VAT rate. Pass `currency` for its exact minimum."""
        return cast(Dict[str, Any], self._t.request("GET", "/api/v1/billing/currencies", query={"currency": currency}))

    def deposit(self, amount_usd: float, currency: str) -> Deposit:
        """Create a top-up: returns the address and the exact amount of the coin to send."""
        res = self._t.request("POST", "/api/v1/billing/deposit", {"amount_usd": amount_usd, "currency": currency})
        return cast(Deposit, res.get("deposit", res))

    def deposits(self) -> List[Deposit]:
        """The last 20 top-ups."""
        return cast(List[Deposit], self._t.request("GET", "/api/v1/billing/deposits").get("deposits", []))

    def deposit_status(self, deposit_id: str) -> Deposit:
        res = self._t.request("GET", "/api/v1/billing/deposits/" + _q(deposit_id))
        return cast(Deposit, res.get("deposit", res))


class Support:
    """`client.support`: the support chat."""

    def __init__(self, t: _Transport):
        self._t = t

    def messages(self) -> List[Dict[str, Any]]:
        return cast(List[Dict[str, Any]], self._t.request("GET", "/api/v1/support").get("messages", []))

    def send(self, message: str) -> List[Dict[str, Any]]:
        """Write to support; returns the last messages of the chat."""
        return cast(List[Dict[str, Any]], self._t.request("POST", "/api/v1/support", {"message": message}).get("messages", []))


class Neckrez:
    """Client for the Neckrez public API.

        from neckrez import Neckrez
        client = Neckrez()                    # reads NECKREZ_API_KEY
        server = client.servers.create("web-1", plan="ion", location="AMS", os="ubuntu",
                                       os_version="24.04", ssh_key=open("id_ed25519.pub").read(), wait=True)
        print(server["ip"])

    The catalogue methods (`plans`, `locations`, `os_images`, `catalog`) need no key.
    """

    def __init__(self, api_key: Optional[str] = None, *, base_url: Optional[str] = None, timeout: float = 60,
                 max_retries: int = 3, user_agent: Optional[str] = None,
                 _sleep: Callable[[float], None] = time.sleep):
        self._t = _Transport(api_key or os.environ.get("NECKREZ_API_KEY"),
                             base_url or os.environ.get("NECKREZ_API_URL") or DEFAULT_BASE_URL,
                             timeout, max_retries, user_agent, _sleep)
        self._catalog_cache: Optional[Dict[str, Any]] = None
        self.servers = Servers(self._t, self.catalog)
        self.backups = Backups(self._t)
        self.billing = BillingAPI(self._t)
        self.support = Support(self._t)

    def catalog(self, refresh: bool = False) -> Dict[str, Any]:
        """The live catalogue (plans, locations, os_images, apps, ...). Cached on the client; no key needed."""
        if self._catalog_cache is None or refresh:
            self._catalog_cache = cast(Dict[str, Any], self._t.request("GET", "/api/meta", auth=False))
        return self._catalog_cache

    def plans(self, *, product: Optional[str] = None, provider: Optional[str] = None,
              location: Optional[str] = None, max_price: Optional[float] = None,
              available: Optional[bool] = None) -> List[Plan]:
        """Plans with live prices. `product` is vps, dedicated, gpu or metal; `max_price` is per month."""
        out = []
        for p in self.catalog().get("plans", []):
            if product and (p.get("product") or "vps") != product:
                continue
            if provider and p.get("provider") != provider:
                continue
            if location and location not in (p.get("locations") or []):
                continue
            if max_price is not None and float(p.get("price_month") or 0) > max_price:
                continue
            if available is not None and bool(p.get("available")) != available:
                continue
            out.append(p)
        return cast(List[Plan], sorted(out, key=lambda p: float(p.get("price_month") or 0)))

    def locations(self, provider: Optional[str] = None) -> List[Location]:
        return cast(List[Location], [l for l in self.catalog().get("locations", [])
                                     if not provider or l.get("provider") == provider])

    def os_images(self, provider: Optional[str] = None) -> List[OSImage]:
        return cast(List[OSImage], [o for o in self.catalog().get("os_images", [])
                                    if not provider or o.get("provider") == provider])

    def providers(self) -> List[Dict[str, Any]]:
        """Clouds that take orders now (needs a key)."""
        return cast(List[Dict[str, Any]], self._t.request("GET", "/api/v1/providers").get("providers", []))


def _q(part: str) -> str:
    return urllib.parse.quote(str(part), safe="")
