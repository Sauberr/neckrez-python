"""Exceptions raised by the client. Every API error is a NeckrezError; catch a subclass to handle one case."""

from __future__ import annotations

from typing import Any, Optional


class NeckrezError(Exception):
    """Base class. `status` is the HTTP status (0 when the server was not reached)."""

    def __init__(self, message: str, status: int = 0, detail: Any = None, required_scope: Optional[str] = None):
        super().__init__(message)
        self.status = status
        self.detail = detail
        self.required_scope = required_scope


class APIConnectionError(NeckrezError):
    """The API could not be reached (DNS, TLS, timeout)."""


class BadRequestError(NeckrezError):
    """400: validation failed, for example an unknown plan, location or SSH key."""


class AuthenticationError(NeckrezError):
    """401: missing, invalid, expired or revoked API key."""


class InsufficientFundsError(NeckrezError):
    """402: the balance does not cover the first hour of the server. Top up and try again."""


class PermissionDeniedError(NeckrezError):
    """403: server limit reached, or the key lacks a permission. `required_scope` names it when known."""


class NotFoundError(NeckrezError):
    """404: not found, or it belongs to another account."""


class RateLimitError(NeckrezError):
    """429 after the client's own retries: 60 requests per minute per key."""


class APIError(NeckrezError):
    """Any other error status (5xx and the rest)."""


class WaitTimeout(NeckrezError):
    """`servers.wait()` gave up before the server reached the wanted status."""


_BY_STATUS = {
    400: BadRequestError,
    401: AuthenticationError,
    402: InsufficientFundsError,
    403: PermissionDeniedError,
    404: NotFoundError,
    429: RateLimitError,
}


def error_for(status: int, payload: Any, required_scope: Optional[str] = None) -> NeckrezError:
    detail = payload.get("detail") if isinstance(payload, dict) else payload
    if isinstance(detail, list):  # FastAPI validation errors
        text = "; ".join(str(d.get("msg", d)) if isinstance(d, dict) else str(d) for d in detail)
    else:
        text = str(detail) if detail else "HTTP " + str(status)
    if required_scope:
        text += " (the key needs the '" + required_scope + "' permission)"
    cls = _BY_STATUS.get(status, APIError)
    return cls(str(status) + ": " + text, status=status, detail=detail, required_scope=required_scope)
