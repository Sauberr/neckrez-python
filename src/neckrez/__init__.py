"""Python client for the Neckrez API: rent VPS, dedicated CPU, GPU and bare metal servers paid in crypto.

    from neckrez import Neckrez
    client = Neckrez()  # NECKREZ_API_KEY from the environment
    for s in client.servers.list():
        print(s["name"], s["status"], s["ip"])

Docs: https://neckrez.tech/docs/sdk
"""

from ._client import DEFAULT_BASE_URL, Neckrez
from ._errors import (APIConnectionError, APIError, AuthenticationError, BadRequestError, InsufficientFundsError,
                      NeckrezError, NotFoundError, PermissionDeniedError, RateLimitError, WaitTimeout)
from ._version import __version__

__all__ = [
    "Neckrez", "DEFAULT_BASE_URL", "__version__",
    "NeckrezError", "APIConnectionError", "APIError", "AuthenticationError", "BadRequestError",
    "InsufficientFundsError", "NotFoundError", "PermissionDeniedError", "RateLimitError", "WaitTimeout",
]
