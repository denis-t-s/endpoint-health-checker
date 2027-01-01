"""Optional Prometheus exporter.

Needs the extra dependency:  pip install "endpoint-health-checker[metrics]"
"""

from __future__ import annotations

from collections.abc import Iterable

from prometheus_client import Counter, Gauge, start_http_server

from .checker import CRITICAL, Result

_LABELS = ["name", "url"]

UP = Gauge(
    "healthcheck_up",
    "1 if the endpoint answered as expected (OK or WARNING), else 0",
    _LABELS,
)
STATE = Gauge("healthcheck_state", "Last check state: 0=OK, 1=WARNING, 2=CRITICAL", _LABELS)
LATENCY = Gauge(
    "healthcheck_latency_seconds",
    "Latency of the last check in seconds (NaN when there was no response)",
    _LABELS,
)
CHECKS = Counter("healthcheck_checks_total", "Checks performed", [*_LABELS, "state"])


def start(port: int) -> None:
    """Serve /metrics on the given port in a background thread."""
    start_http_server(port)


def record(results: Iterable[Result]) -> None:
    """Update the metrics with the latest round of results."""
    for result in results:
        labels = {"name": result.name, "url": result.url}
        UP.labels(**labels).set(0 if result.code == CRITICAL else 1)
        STATE.labels(**labels).set(result.code)
        LATENCY.labels(**labels).set(
            float("nan") if result.latency_ms is None else result.latency_ms / 1000
        )
        CHECKS.labels(**labels, state=result.state).inc()
