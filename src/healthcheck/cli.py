"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor

from . import __version__
from .checker import Endpoint, Result, check_endpoint
from .config import ConfigError, load_endpoints

# Exit codes follow the monitoring-plugin convention:
#   0 = everything OK, 1 = at least one WARNING, 2 = at least one CRITICAL,
#   3 = UNKNOWN: we could not even run the checks (bad config, bad arguments).
EXIT_UNKNOWN = 3


class _Parser(argparse.ArgumentParser):
    def error(self, message: str):  # argparse exits with 2 by default, which would mean CRITICAL
        self.print_usage(sys.stderr)
        self.exit(EXIT_UNKNOWN, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="healthcheck",
        description="Check the HTTP endpoints listed in a YAML file.",
    )
    parser.add_argument("-c", "--config", required=True, help="path to the YAML config file")
    parser.add_argument(
        "-i",
        "--interval",
        type=float,
        default=0,
        metavar="SECONDS",
        help="repeat the checks every SECONDS (default: run once and exit)",
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=("json", "text"),
        default="json",
        help="output format: json = one object per line (default), text = human readable",
    )
    parser.add_argument(
        "--metrics-port",
        type=int,
        metavar="PORT",
        help="expose Prometheus metrics on this port (needs --interval and the [metrics] extra)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def run_checks(endpoints: Sequence[Endpoint]) -> list[Result]:
    """Run all checks at the same time; they spend their time waiting on the network."""
    with ThreadPoolExecutor(max_workers=min(8, len(endpoints))) as pool:
        return list(pool.map(check_endpoint, endpoints))  # map() keeps the config order


def format_result(result: Result, fmt: str) -> str:
    if fmt == "json":
        return json.dumps(result.to_dict(), separators=(",", ":"))
    status = "-" if result.http_status is None else str(result.http_status)
    latency = "-" if result.latency_ms is None else f"{result.latency_ms:.1f} ms"
    line = f"{result.state:<8} {result.name:<24} {status:>3} {latency:>10}"
    return f"{line}  {result.reason}" if result.reason else line


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.interval < 0:
        print("error: --interval cannot be negative", file=sys.stderr)
        return EXIT_UNKNOWN
    if args.metrics_port is not None and args.interval <= 0:
        print(
            "error: --metrics-port needs --interval (the exporter must keep running)",
            file=sys.stderr,
        )
        return EXIT_UNKNOWN

    try:
        endpoints = load_endpoints(args.config)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return EXIT_UNKNOWN

    record = None
    if args.metrics_port is not None:
        try:
            from . import metrics
        except ImportError:
            print(
                "error: metrics need an extra package: "
                "pip install 'endpoint-health-checker[metrics]'",
                file=sys.stderr,
            )
            return EXIT_UNKNOWN
        try:
            metrics.start(args.metrics_port)
        except OSError as exc:
            print(
                f"error: cannot start metrics server on port {args.metrics_port}: {exc}",
                file=sys.stderr,
            )
            return EXIT_UNKNOWN
        record = metrics.record

    try:
        while True:
            results = run_checks(endpoints)
            for result in results:
                print(format_result(result, args.format), flush=True)
            if record is not None:
                record(results)
            if args.interval <= 0:
                return max(result.code for result in results)
            time.sleep(args.interval)
    except KeyboardInterrupt:  # Ctrl+C is the normal way to stop loop mode
        return 0
