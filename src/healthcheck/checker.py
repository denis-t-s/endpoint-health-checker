"""Core logic: probe one HTTP endpoint and describe the outcome as a Result."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

import requests

# Severity levels follow the classic monitoring-plugin convention
# (Nagios / Icinga / Sensu): 0 = OK, 1 = WARNING, 2 = CRITICAL.
OK, WARNING, CRITICAL = 0, 1, 2
STATE_NAMES = {OK: "OK", WARNING: "WARNING", CRITICAL: "CRITICAL"}


@dataclass(frozen=True)
class Endpoint:
    """One thing to check, as described in the YAML config."""

    name: str
    url: str
    expected_status: int = 200
    timeout_seconds: float = 5.0
    max_latency_ms: float | None = None  # a correct but slower response -> WARNING
    contains: str | None = None  # text that must appear in the response body
    verify_tls: bool = True


@dataclass(frozen=True)
class Result:
    """The outcome of one check. This is what gets logged as a JSON line."""

    name: str
    url: str
    state: str  # "OK", "WARNING" or "CRITICAL"
    code: int  # 0, 1 or 2 - the same thing as state, handy for exit codes
    http_status: int | None  # None when we never got a response
    latency_ms: float | None  # None when we never got a response
    reason: str | None  # None when everything is fine
    checked_at: str  # ISO-8601, UTC

    def to_dict(self) -> dict:
        return asdict(self)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _result(
    ep: Endpoint,
    code: int,
    http_status: int | None = None,
    latency_ms: float | None = None,
    reason: str | None = None,
) -> Result:
    return Result(
        name=ep.name,
        url=ep.url,
        state=STATE_NAMES[code],
        code=code,
        http_status=http_status,
        latency_ms=latency_ms,
        reason=reason,
        checked_at=_now(),
    )


def check_endpoint(ep: Endpoint) -> Result:
    """Send one GET request and judge the response.

    Hard failures (no response, wrong status, missing text) are CRITICAL.
    A correct response that is slower than ``max_latency_ms`` is only a WARNING.
    """
    started = time.perf_counter()
    try:
        response = requests.get(ep.url, timeout=ep.timeout_seconds, verify=ep.verify_tls)
    except requests.exceptions.Timeout:
        return _result(ep, CRITICAL, reason=f"timeout after {ep.timeout_seconds:g}s")
    except requests.exceptions.SSLError as exc:
        # SSLError is a subclass of ConnectionError, so it must be caught first.
        return _result(ep, CRITICAL, reason=f"TLS error ({type(exc).__name__})")
    except requests.exceptions.ConnectionError:
        return _result(ep, CRITICAL, reason="connection failed")
    except requests.exceptions.RequestException as exc:
        return _result(ep, CRITICAL, reason=f"request error ({type(exc).__name__})")

    latency_ms = round((time.perf_counter() - started) * 1000, 1)

    problems: list[str] = []
    if response.status_code != ep.expected_status:
        problems.append(f"expected status {ep.expected_status}, got {response.status_code}")
    if ep.contains is not None and ep.contains not in response.text:
        problems.append(f"body does not contain {ep.contains!r}")
    if problems:
        return _result(ep, CRITICAL, response.status_code, latency_ms, "; ".join(problems))

    if ep.max_latency_ms is not None and latency_ms > ep.max_latency_ms:
        reason = f"latency {latency_ms:g}ms above limit {ep.max_latency_ms:g}ms"
        return _result(ep, WARNING, response.status_code, latency_ms, reason)

    return _result(ep, OK, response.status_code, latency_ms)
