import socket

from healthcheck.checker import CRITICAL, OK, WARNING, Endpoint, check_endpoint


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_healthy_endpoint_is_ok(base_url):
    result = check_endpoint(Endpoint("ok", f"{base_url}/ok"))

    assert result.code == OK
    assert result.state == "OK"
    assert result.http_status == 200
    assert result.reason is None
    assert result.latency_ms is not None


def test_wrong_status_is_critical(base_url):
    result = check_endpoint(Endpoint("broken", f"{base_url}/error"))

    assert result.code == CRITICAL
    assert result.http_status == 500
    assert "expected status 200, got 500" in result.reason


def test_expected_status_can_be_changed(base_url):
    result = check_endpoint(Endpoint("gone", f"{base_url}/missing", expected_status=404))

    assert result.code == OK


def test_missing_text_is_critical(base_url):
    result = check_endpoint(Endpoint("body", f"{base_url}/ok", contains="not on this page"))

    assert result.code == CRITICAL
    assert "does not contain" in result.reason


def test_present_text_is_ok(base_url):
    result = check_endpoint(Endpoint("body", f"{base_url}/ok", contains="hello"))

    assert result.code == OK


def test_slow_but_correct_response_is_only_a_warning(base_url):
    endpoint = Endpoint("slow", f"{base_url}/slow", max_latency_ms=100, timeout_seconds=3)

    result = check_endpoint(endpoint)

    assert result.code == WARNING
    assert result.http_status == 200
    assert "above limit" in result.reason


def test_timeout_is_critical(base_url):
    result = check_endpoint(Endpoint("slow", f"{base_url}/slow", timeout_seconds=0.1))

    assert result.code == CRITICAL
    assert result.reason.startswith("timeout")
    assert result.http_status is None
    assert result.latency_ms is None


def test_connection_refused_is_critical():
    url = f"http://127.0.0.1:{_free_port()}/"

    result = check_endpoint(Endpoint("down", url, timeout_seconds=1))

    assert result.code == CRITICAL
    assert result.reason == "connection failed"


def test_result_serialises_to_a_plain_dict(base_url):
    data = check_endpoint(Endpoint("ok", f"{base_url}/ok")).to_dict()

    assert set(data) == {
        "name",
        "url",
        "state",
        "code",
        "http_status",
        "latency_ms",
        "reason",
        "checked_at",
    }
