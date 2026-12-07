# neckrez

[![tests](https://github.com/Sauberr/neckrez-python/actions/workflows/test.yml/badge.svg)](https://github.com/Sauberr/neckrez-python/actions/workflows/test.yml)
[![PyPI](https://img.shields.io/pypi/v/neckrez)](https://pypi.org/project/neckrez/)

Python client for the [Neckrez API](https://neckrez.tech/docs/api). Rent VPS, dedicated CPU, NVIDIA GPU and bare metal servers paid in crypto, and manage them from Python.

- Standard library only, no dependencies. Python 3.8+.
- Typed: `py.typed` is included, and responses have TypedDict shapes.
- Retries 429 and 5xx with backoff. Each HTTP error raises its own exception class.

## Install

```bash
pip install neckrez
```

## Quick start

Create an API key at [neckrez.tech/dashboard/api-keys](https://neckrez.tech/dashboard/api-keys). Put it in `NECKREZ_API_KEY` or pass it to the client.

```python
from pathlib import Path
from neckrez import Neckrez

client = Neckrez()  # reads NECKREZ_API_KEY

# The catalogue needs no key
for plan in client.plans(product="vps", location="AMS", max_price=20)[:5]:
    print(plan["id"], plan["provider"], plan["price_month"])

server = client.servers.create(
    "web-1",
    plan="ion",
    location="AMS",
    os="ubuntu",
    os_version="24.04",
    ssh_key=Path("~/.ssh/id_ed25519.pub").expanduser().read_text(),
    wait=True,                      # returns once the server is running
)
print(server["ip"])

client.servers.delete(server["id"])  # billing stops
```

## What it covers

| Area | Methods |
|---|---|
| Catalogue (no key) | `catalog()`, `plans(product=, provider=, location=, max_price=, available=)`, `locations()`, `os_images()` |
| Servers | `servers.list()`, `get(id)`, `find(name)`, `create(...)`, `create_many(name, count, ...)`, `rename(id, name)`, `start`, `stop`, `reboot`, `swap_ip`, `reset_password(id, password="", port=22)`, `set_auto_renew(id, enabled)`, `delete(id)`, `wait(id, status="running")` |
| Backups | `backups.list()`, `create(server_id, label="")`, `restore(id)`, `delete(id)` |
| Billing | `billing.get()`, `balance()`, `transactions()`, `currencies(currency=None)`, `deposit(amount_usd, currency)`, `deposits()`, `deposit_status(id)` |
| Support | `support.messages()`, `support.send(text)` |
| Providers | `providers()` |

Responses are plain dicts with the same fields as the [REST API](https://neckrez.tech/docs/api).

## Top up with crypto

```python
coins = client.billing.currencies()["currencies"]           # ids such as "btc", "usdtbsc", "xmr"
d = client.billing.deposit(20, "usdtbsc")
print("send", d["pay_amount"], d["coin"], "to", d["address"])
print(client.billing.deposit_status(d["id"])["status"])     # completed once the network confirms
```

A key needs the `billing` permission to create top-ups.

## Errors

```python
from neckrez import InsufficientFundsError, PermissionDeniedError, NeckrezError

try:
    client.servers.create("gpu-1", plan="vcg-a16-6c-60g-16vram", location="FRA")
except InsufficientFundsError:
    print("top up first")
except PermissionDeniedError as e:
    print("the key needs:", e.required_scope)
except NeckrezError as e:
    print(e.status, e)
```

| Exception | When |
|---|---|
| `BadRequestError` | 400, for example an unknown plan or location |
| `AuthenticationError` | 401, the key is missing, wrong, expired or revoked |
| `InsufficientFundsError` | 402, the balance does not cover the first hour |
| `PermissionDeniedError` | 403, the key lacks a permission (`required_scope`) or the server limit is reached |
| `NotFoundError` | 404 |
| `RateLimitError` | 429 after retries (60 requests per minute per key) |
| `APIError` | any other status |
| `APIConnectionError` | the API could not be reached |
| `WaitTimeout` | `servers.wait()` gave up |

All of them inherit from `NeckrezError`.

## Options

```python
Neckrez(
    api_key="nek_...",                 # default: NECKREZ_API_KEY
    base_url="https://neckrez.tech",   # default: NECKREZ_API_URL or https://neckrez.tech
    timeout=60,                        # seconds per request
    max_retries=3,                     # for 429, 502, 503, 504
)
```

## Related

- [neckrez-cli](https://github.com/Sauberr/neckrez-cli): the same API from the terminal (`pip install neckrez-cli`)
- [neckrez on npm](https://www.npmjs.com/package/neckrez): JavaScript and TypeScript client
- [Terraform / OpenTofu provider](https://search.opentofu.org/provider/sauberr/neckrez/latest)
- [MCP server](https://neckrez.tech/docs/mcp) for AI assistants
- All tools: [neckrez.tech/docs/sdk](https://neckrez.tech/docs/sdk)

## License

MIT
