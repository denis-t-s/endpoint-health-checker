"""Load and validate the YAML config file."""

from __future__ import annotations

from pathlib import Path

import yaml

from .checker import Endpoint

_FIELDS = {
    "name",
    "url",
    "expected_status",
    "timeout_seconds",
    "max_latency_ms",
    "contains",
    "verify_tls",
}
_REQUIRED = {"name", "url"}


class ConfigError(ValueError):
    """The config file is missing, unreadable or invalid."""


def load_endpoints(path: str | Path) -> list[Endpoint]:
    """Read the YAML file and return validated Endpoint objects."""
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"config file not found: {path}") from None
    except OSError as exc:
        raise ConfigError(f"cannot read config file: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML: {exc}") from exc

    items = raw.get("endpoints") if isinstance(raw, dict) else None
    if not isinstance(items, list) or not items:
        raise ConfigError("config must contain a non-empty 'endpoints' list")

    endpoints: list[Endpoint] = []
    seen: set[str] = set()
    for index, item in enumerate(items, start=1):
        endpoint = _parse_endpoint(item, index)
        if endpoint.name in seen:
            raise ConfigError(f"endpoint #{index}: duplicate name {endpoint.name!r}")
        seen.add(endpoint.name)
        endpoints.append(endpoint)
    return endpoints


def _parse_endpoint(item: object, index: int) -> Endpoint:
    where = f"endpoint #{index}"
    if not isinstance(item, dict):
        raise ConfigError(f"{where}: must be a mapping of settings")

    unknown = set(item) - _FIELDS
    if unknown:  # catching typos early is friendlier than silently ignoring them
        raise ConfigError(f"{where}: unknown field(s): {', '.join(sorted(map(str, unknown)))}")
    missing = _REQUIRED - set(item)
    if missing:
        raise ConfigError(f"{where}: missing field(s): {', '.join(sorted(missing))}")

    name, url = item["name"], item["url"]
    if not isinstance(name, str) or not name.strip():
        raise ConfigError(f"{where}: 'name' must be a non-empty string")
    where = f"{where} ({name})"
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        raise ConfigError(f"{where}: 'url' must start with http:// or https://")

    expected_status = item.get("expected_status", 200)
    if isinstance(expected_status, bool) or not isinstance(expected_status, int):
        raise ConfigError(f"{where}: 'expected_status' must be an integer")
    if not 100 <= expected_status <= 599:
        raise ConfigError(f"{where}: 'expected_status' must be between 100 and 599")

    contains = item.get("contains")
    if contains is not None and not isinstance(contains, str):
        raise ConfigError(f"{where}: 'contains' must be a string")

    verify_tls = item.get("verify_tls", True)
    if not isinstance(verify_tls, bool):
        raise ConfigError(f"{where}: 'verify_tls' must be true or false")

    return Endpoint(
        name=name,
        url=url,
        expected_status=expected_status,
        timeout_seconds=_positive_number(item, "timeout_seconds", where, default=5.0),
        max_latency_ms=_positive_number(item, "max_latency_ms", where, default=None),
        contains=contains,
        verify_tls=verify_tls,
    )


def _positive_number(item: dict, key: str, where: str, default: float | None) -> float | None:
    value = item.get(key, default)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ConfigError(f"{where}: '{key}' must be a number greater than 0")
    return float(value)
