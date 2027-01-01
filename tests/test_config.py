import textwrap

import pytest

from healthcheck.config import ConfigError, load_endpoints


def write(tmp_path, text: str):
    path = tmp_path / "endpoints.yaml"
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return path


def test_defaults_are_filled_in(tmp_path):
    path = write(
        tmp_path,
        """
        endpoints:
          - name: web
            url: https://example.com
        """,
    )

    (endpoint,) = load_endpoints(path)

    assert endpoint.name == "web"
    assert endpoint.expected_status == 200
    assert endpoint.timeout_seconds == 5.0
    assert endpoint.max_latency_ms is None
    assert endpoint.contains is None
    assert endpoint.verify_tls is True


def test_all_fields_are_read(tmp_path):
    path = write(
        tmp_path,
        """
        endpoints:
          - name: api
            url: http://localhost:8080/health
            expected_status: 204
            timeout_seconds: 2
            max_latency_ms: 250
            contains: ok
            verify_tls: false
        """,
    )

    (endpoint,) = load_endpoints(path)

    assert endpoint.expected_status == 204
    assert endpoint.timeout_seconds == 2.0
    assert endpoint.max_latency_ms == 250.0
    assert endpoint.contains == "ok"
    assert endpoint.verify_tls is False


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_endpoints(tmp_path / "nope.yaml")


def test_invalid_yaml(tmp_path):
    path = write(tmp_path, "endpoints: [unclosed")

    with pytest.raises(ConfigError, match="invalid YAML"):
        load_endpoints(path)


@pytest.mark.parametrize("body", ["{}", "endpoints: []", "endpoints: nope", "- just\n- a list"])
def test_endpoints_list_is_required(tmp_path, body):
    with pytest.raises(ConfigError, match="non-empty 'endpoints' list"):
        load_endpoints(write(tmp_path, body))


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ("{name: a}", "missing field"),
        ("{url: https://example.com}", "missing field"),
        ("{name: a, url: ftp://example.com}", "must start with http"),
        ("{name: a, url: https://example.com, timout_seconds: 2}", "unknown field"),
        ("{name: a, url: https://example.com, timeout_seconds: fast}", "greater than 0"),
        ("{name: a, url: https://example.com, timeout_seconds: 0}", "greater than 0"),
        ("{name: a, url: https://example.com, expected_status: true}", "must be an integer"),
        ("{name: a, url: https://example.com, expected_status: 999}", "between 100 and 599"),
        ("{name: a, url: https://example.com, verify_tls: maybe}", "true or false"),
        ("{name: '', url: https://example.com}", "non-empty string"),
        ("just a string", "must be a mapping"),
    ],
)
def test_bad_entries_are_rejected(tmp_path, entry, message):
    path = write(tmp_path, f"endpoints:\n  - {entry}\n")

    with pytest.raises(ConfigError, match=message):
        load_endpoints(path)


def test_duplicate_names_are_rejected(tmp_path):
    path = write(
        tmp_path,
        """
        endpoints:
          - {name: web, url: https://example.com}
          - {name: web, url: https://example.org}
        """,
    )

    with pytest.raises(ConfigError, match="duplicate name"):
        load_endpoints(path)
