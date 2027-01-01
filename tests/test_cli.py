import json
import textwrap

import pytest

from healthcheck import __version__
from healthcheck.cli import EXIT_UNKNOWN, main


def write_config(tmp_path, body: str) -> str:
    path = tmp_path / "endpoints.yaml"
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return str(path)


def test_all_ok_exits_zero_and_logs_json(tmp_path, base_url, capsys):
    config = write_config(
        tmp_path,
        f"""
        endpoints:
          - name: ok
            url: {base_url}/ok
        """,
    )

    assert main(["--config", config]) == 0

    line = json.loads(capsys.readouterr().out)
    assert line["name"] == "ok"
    assert line["state"] == "OK"


def test_a_critical_endpoint_makes_the_exit_code_two(tmp_path, base_url, capsys):
    config = write_config(
        tmp_path,
        f"""
        endpoints:
          - name: ok
            url: {base_url}/ok
          - name: broken
            url: {base_url}/error
        """,
    )

    assert main(["--config", config]) == 2

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(line["name"], line["state"]) for line in lines] == [
        ("ok", "OK"),
        ("broken", "CRITICAL"),
    ]


def test_only_a_warning_makes_the_exit_code_one(tmp_path, base_url):
    config = write_config(
        tmp_path,
        f"""
        endpoints:
          - name: slow
            url: {base_url}/slow
            max_latency_ms: 100
            timeout_seconds: 3
        """,
    )

    assert main(["--config", config]) == 1


def test_text_format_is_human_readable(tmp_path, base_url, capsys):
    config = write_config(
        tmp_path,
        f"""
        endpoints:
          - name: broken
            url: {base_url}/error
        """,
    )

    main(["--config", config, "--format", "text"])

    out = capsys.readouterr().out
    assert out.startswith("CRITICAL")
    assert "broken" in out
    assert "expected status 200, got 500" in out


def test_bad_config_exits_three(tmp_path, capsys):
    assert main(["--config", str(tmp_path / "missing.yaml")]) == EXIT_UNKNOWN

    assert "config error" in capsys.readouterr().err


def test_missing_required_argument_exits_three():
    with pytest.raises(SystemExit) as excinfo:
        main([])

    assert excinfo.value.code == EXIT_UNKNOWN


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])

    assert excinfo.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_metrics_port_needs_an_interval(tmp_path, base_url, capsys):
    config = write_config(
        tmp_path,
        f"""
        endpoints:
          - name: ok
            url: {base_url}/ok
        """,
    )

    assert main(["--config", config, "--metrics-port", "9877"]) == EXIT_UNKNOWN
    assert "--interval" in capsys.readouterr().err


def test_loop_mode_stops_cleanly_on_ctrl_c(tmp_path, base_url, capsys, monkeypatch):
    config = write_config(
        tmp_path,
        f"""
        endpoints:
          - name: ok
            url: {base_url}/ok
        """,
    )

    def stop(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr("healthcheck.cli.time.sleep", stop)

    assert main(["--config", config, "--interval", "30"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1  # one round of checks, then Ctrl+C
