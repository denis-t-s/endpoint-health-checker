# endpoint-health-checker

[![CI](https://github.com/denis-t-s/endpoint-health-checker/actions/workflows/ci.yml/badge.svg)](https://github.com/denis-t-s/endpoint-health-checker/actions/workflows/ci.yml)

A small command-line tool that checks HTTP endpoints listed in a YAML file, prints one JSON line per check and exits with a **monitoring-style exit code** (`0` OK, `1` WARNING, `2` CRITICAL, `3` UNKNOWN). That makes it easy to run from cron, systemd timers, CI jobs or any Nagios-style monitoring. It can also run continuously and expose **Prometheus metrics**.

> **Learning project.** It covers the everyday NOC questions: is it up, does it answer correctly, is it slow? It is not a replacement for tools like Prometheus `blackbox_exporter` or Uptime Kuma.

## Quick start

```bash
git clone https://github.com/denis-t-s/endpoint-health-checker.git
cd endpoint-health-checker
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# something to check, plus a config file
python3 -m http.server 8000 --bind 127.0.0.1 &
cat > endpoints.yaml <<'EOF'
endpoints:
  - name: local-dev-server
    url: http://127.0.0.1:8000/
    max_latency_ms: 500
  - name: missing-page
    url: http://127.0.0.1:8000/nope
  - name: nothing-listens-here
    url: http://127.0.0.1:9/
    timeout_seconds: 2
EOF

healthcheck --config endpoints.yaml --format text
echo "exit code: $?"
```

```text
OK       local-dev-server         200     5.2 ms
CRITICAL missing-page             404     5.1 ms  expected status 200, got 404
CRITICAL nothing-listens-here       -          -  connection failed
exit code: 2
```

The default output format is JSON, one object per line, which is easy to ship to a log system:

```json
{"name":"missing-page","url":"http://127.0.0.1:8000/nope","state":"CRITICAL","code":2,"http_status":404,"latency_ms":3.7,"reason":"expected status 200, got 404","checked_at":"2026-12-29T13:19:56+00:00"}
```

`endpoints.example.yaml` lists every option with comments.

## Configuration

Only `name` and `url` are required.

| Field             | Default | Meaning                                                              |
| ----------------- | ------- | -------------------------------------------------------------------- |
| `name`            | -       | Unique label used in the output and in metrics                       |
| `url`             | -       | `http://` or `https://` URL, requested with GET (redirects followed) |
| `expected_status` | `200`   | Any other final status is CRITICAL                                   |
| `timeout_seconds` | `5`     | No answer in time is CRITICAL                                        |
| `max_latency_ms`  | none    | A correct answer slower than this is a WARNING                       |
| `contains`        | none    | Text that must appear in the response body, otherwise CRITICAL       |
| `verify_tls`      | `true`  | Set `false` for self-signed certificates                             |

The file is validated before anything runs. Typos such as `timout_seconds`, wrong types and duplicate names are reported with a clear message instead of being ignored.

## Exit codes

| Code | State    | Meaning                                                                                          |
| ---- | -------- | ------------------------------------------------------------------------------------------------ |
| 0    | OK       | Every endpoint answered as expected                                                              |
| 1    | WARNING  | At least one endpoint was correct but slower than `max_latency_ms`, and none failed              |
| 2    | CRITICAL | At least one endpoint failed: timeout, connection or TLS error, wrong status, missing text       |
| 3    | UNKNOWN  | The checks could not run: bad config file or bad command-line arguments                         |

With several endpoints the worst state wins. In `--interval` mode the program keeps running and exits `0` on Ctrl+C.

## Run continuously, with Prometheus metrics

```bash
pip install -e ".[metrics]"
healthcheck -c endpoints.yaml --interval 30 --metrics-port 9877
curl -s localhost:9877/metrics | grep '^healthcheck_'
```

| Metric                        | Type    | Meaning                                                 |
| ----------------------------- | ------- | ------------------------------------------------------- |
| `healthcheck_up`              | gauge   | `1` = answered as expected (OK or WARNING), `0` = CRITICAL |
| `healthcheck_state`           | gauge   | `0` OK, `1` WARNING, `2` CRITICAL                       |
| `healthcheck_latency_seconds` | gauge   | Latency of the last check, `NaN` if there was no answer |
| `healthcheck_checks_total`    | counter | Checks performed, labelled by `state`                   |

Prometheus scrape config and an alert rule:

```yaml
# prometheus.yml
scrape_configs:
  - job_name: healthcheck
    static_configs:
      - targets: ["localhost:9877"]
```

```yaml
# rules.yml
groups:
  - name: healthcheck
    rules:
      - alert: EndpointDown
        expr: healthcheck_up == 0
        for: 2m
        labels:
          severity: critical
```

## Docker

```bash
docker build -t endpoint-health-checker .
docker run --rm -v "$PWD/endpoints.yaml:/config/endpoints.yaml:ro" \
  endpoint-health-checker -c /config/endpoints.yaml -f text
```

Run it as a small service with metrics:

```bash
docker run -d --name healthcheck -p 9877:9877 \
  -v "$PWD/endpoints.yaml:/config/endpoints.yaml:ro" \
  endpoint-health-checker -c /config/endpoints.yaml -i 30 --metrics-port 9877
```

Inside a container `127.0.0.1` is the container itself, so use real hostnames, `--network host` or `host.docker.internal` to reach services on the host. The image is based on `python:3.13-slim`, runs as a non-root user and starts with `--help` unless you pass arguments.

Pushing a tag such as `v0.1.0` makes the release workflow build the image and publish it to GitHub Container Registry as `ghcr.io/denis-t-s/endpoint-health-checker`.

## systemd timer

`deploy/` has an example service and timer that run the check every minute. A WARNING or CRITICAL result (exit code 1 or 2) makes systemd mark the run as failed, so `systemctl --failed` and `journalctl` show problems right away.

```bash
sudo python3 -m venv /opt/healthcheck
sudo /opt/healthcheck/bin/pip install .
sudo ln -s /opt/healthcheck/bin/healthcheck /usr/local/bin/healthcheck

sudo mkdir -p /etc/healthcheck
sudo cp endpoints.example.yaml /etc/healthcheck/endpoints.yaml
sudo cp deploy/healthcheck.service deploy/healthcheck.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now healthcheck.timer

systemctl list-timers healthcheck.timer
journalctl -u healthcheck.service -n 20
```

The service uses `DynamicUser=yes`, so `/etc/healthcheck/endpoints.yaml` must be readable by everyone (mode `0644`).

## Design notes

- **Exit codes follow the Nagios plugin convention.** That is what makes the tool reusable from cron, systemd, CI and monitoring agents. `argparse` normally exits with `2` on a usage error, which would look like CRITICAL, so the parser is overridden to exit with `3`.
- **WARNING is not CRITICAL.** A correct answer that is slow is a different problem from a broken service, similar to separating a latency target from an availability target.
- **Concurrency.** Checks spend their time waiting on the network, so a small `ThreadPoolExecutor` (at most 8 workers) is enough, and `pool.map` keeps results in config order.
- **Tests run offline.** A local `ThreadingHTTPServer` on a free port serves `/ok`, `/error` and `/slow`, so tests are fast and need no internet.
- **`src/` layout.** Tests exercise the installed package, not whatever happens to be in the working directory.
- **Known limits.** `timeout_seconds` is the `requests` connect and read timeout, not a hard cap on total request time. Only plain `GET` requests are made, and redirects are always followed.

## Project layout

```text
src/healthcheck/
  checker.py    Endpoint and Result dataclasses, check_endpoint()
  config.py     YAML loading and validation
  cli.py        arguments, concurrency, output, exit codes
  metrics.py    optional Prometheus exporter
tests/          pytest suite with a local HTTP server
deploy/         systemd service and timer
```

## Development

```bash
pip install -e ".[dev]"
ruff check .
pytest -q
```

CI runs ruff and pytest on Python 3.11 and 3.13 and builds the Docker image on every push to `main` and every pull request.

## Ideas to extend it

- A `follow_redirects` option, so `301` and `302` can be checked directly
- Warn when a TLS certificate expires in fewer than N days
- Retries, or "N failures in a row" before a check turns CRITICAL
- In loop mode, print only when the state changes
- Slack or Teams webhook notifications
- Other check types: TCP port, DNS, ICMP ping
- Custom HTTP methods, headers and basic auth

## License

[MIT](LICENSE)
