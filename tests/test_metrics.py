import pytest

pytest.importorskip("prometheus_client")

from prometheus_client import generate_latest  # noqa: E402

from healthcheck import metrics  # noqa: E402
from healthcheck.checker import Result  # noqa: E402


def make_result(name, code, state, latency_ms, http_status=200, reason=None):
    return Result(
        name=name,
        url=f"http://{name}.test",
        state=state,
        code=code,
        http_status=http_status,
        latency_ms=latency_ms,
        reason=reason,
        checked_at="2026-01-01T00:00:00+00:00",
    )


def exposed() -> str:
    return generate_latest().decode()


def test_ok_result_is_exported():
    metrics.record([make_result("fine", 0, "OK", 123.0)])

    text = exposed()
    assert 'healthcheck_up{name="fine",url="http://fine.test"} 1.0' in text
    assert 'healthcheck_state{name="fine",url="http://fine.test"} 0.0' in text
    assert 'healthcheck_latency_seconds{name="fine",url="http://fine.test"} 0.123' in text


def test_critical_result_without_response_is_exported():
    metrics.record(
        [make_result("dead", 2, "CRITICAL", None, http_status=None, reason="connection failed")]
    )

    text = exposed()
    assert 'healthcheck_up{name="dead",url="http://dead.test"} 0.0' in text
    assert 'healthcheck_state{name="dead",url="http://dead.test"} 2.0' in text
    assert 'healthcheck_latency_seconds{name="dead",url="http://dead.test"} NaN' in text


def test_warning_still_counts_as_up():
    metrics.record([make_result("slowpoke", 1, "WARNING", 900.0)])

    assert 'healthcheck_up{name="slowpoke",url="http://slowpoke.test"} 1.0' in exposed()


def test_check_counter_increases():
    metrics.record([make_result("counted", 0, "OK", 10.0)])
    metrics.record([make_result("counted", 0, "OK", 10.0)])

    line = 'healthcheck_checks_total{name="counted",state="OK",url="http://counted.test"} 2.0'
    assert line in exposed()
