"""Shapes of the objects the API returns. They are plain dicts at runtime; these TypedDicts only help
editors and type checkers. Fields may be added by the API at any time, so code should not assume a
dict has only these keys."""

from __future__ import annotations

from typing import List, Optional, TypedDict


class Location(TypedDict, total=False):
    code: str
    city: str
    country: str
    region: str
    provider: str


class ServerPlan(TypedDict, total=False):
    id: str
    vcpu: int
    ram_gb: float
    disk_gb: int
    bandwidth_tb: float
    price_month: float
    price_hour: float


class ServerOS(TypedDict, total=False):
    name: str
    version: str
    app: str


class Recovery(TypedDict, total=False):
    available: bool
    state: str
    key: str
    fingerprint: str


class Server(TypedDict, total=False):
    id: str
    name: str
    provider: str
    status: str  # installing | running | stopped | rebooting | suspended | archiving
    ip: str
    ipv6: str
    login: str
    location: Location
    os: ServerOS
    plan: ServerPlan
    billing_mode: str  # hourly | monthly
    recovery: Recovery
    created_at: float


class Plan(TypedDict, total=False):
    id: str
    name: str
    type: str
    product: str  # vps | dedicated | gpu | metal
    provider: str
    vcpu: int
    ram_gb: float
    disk_gb: int
    disk_kind: str
    bandwidth_tb: float
    price_month: float
    price_hour: float
    locations: List[str]
    available: bool


class OSImage(TypedDict, total=False):
    id: str
    name: str
    versions: List[str]
    provider: str


class Backup(TypedDict, total=False):
    id: str
    server_id: str
    label: str
    status: str  # pending | available | expired | error
    provider: str
    plan_id: str
    created_at: float
    expires_at: float


class Transaction(TypedDict, total=False):
    id: str
    amount: float
    vat: float
    kind: str
    method: str
    status: str
    description: str
    created_at: float


class Billing(TypedDict, total=False):
    balance: float
    transactions: List[Transaction]


class Deposit(TypedDict, total=False):
    id: str
    status: str  # pending | completed | failed | expired | refunded
    amount_usd: float
    vat_usd: float
    total_usd: float
    currency: str
    coin: str
    network: str
    address: str
    pay_amount: float
    expires_at: Optional[float]
    created_at: float


class Credentials(TypedDict, total=False):
    login: str
    password: str


class BulkResult(TypedDict, total=False):
    ok: bool
    created: List[Server]
    failed: List[dict]
