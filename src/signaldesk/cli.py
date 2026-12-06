"""Dependency-free command line entry points."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from .benchmark import run_benchmark
from .engine import load_policy
from .io import read_calls
from .models import ValidationError
from .reporting import build_report, write_report
from .samples import demo_calls
from .server import serve

ROOT = Path(__file__).resolve().parents[2]


def run_tests():
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    return subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                          cwd=ROOT, env=env, check=False).returncode


def _show(report, directory):
    json_path, html_path = write_report(report, directory)
    s = report["summary"]
    print(f"Audited {s['total_calls']} calls: {s['violation_calls']} with violations, "
          f"{s['review_calls']} need review, {s['pass_calls']} with no findings.")
    print(f"Measured batch audit: {report['duration_ms']:.3f} ms")
    print(f"JSON: {json_path.resolve()}\nHTML: {html_path.resolve()}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="SignalDesk: offline voice-agent transcript/event safety audits")
    sub = parser.add_subparsers(dest="command")
    demo = sub.add_parser("demo", help="Run tests and audit bundled examples end-to-end")
    demo.add_argument("--output", type=Path, default=ROOT / "output")
    server = sub.add_parser("serve", help="Start the local dashboard")
    server.add_argument("--port", type=int, default=8765)
    server.add_argument("--host", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1",
                        help="Use 0.0.0.0 only inside a locally published container")
    server.add_argument("--allow-authority", action="append", dest="allowed_authorities",
                        help="Explicit localhost:port or 127.0.0.1:port for mapped ports; repeat as needed")
    audit = sub.add_parser("audit", help="Audit a JSON/JSONL batch of up to 500 calls")
    audit.add_argument("input", type=Path)
    audit.add_argument("--policy", type=Path)
    audit.add_argument("--output", type=Path, default=ROOT / "output")
    bench = sub.add_parser("benchmark", help="Measure sequential synthetic auditing throughput")
    bench.add_argument("--calls", type=int, default=100000)
    bench.add_argument("--seed", type=int, default=42)
    bench.add_argument("--repeats", type=int, default=3)
    bench.add_argument("--output", type=Path, default=ROOT / "benchmarks" / "latest.json")
    sub.add_parser("test", help="Run invariant and integration tests")
    args = parser.parse_args(argv)
    try:
        if args.command in (None, "demo"):
            code = run_tests()
            if code:
                return code
            _show(build_report(demo_calls(), dataset="Synthetic demo"), getattr(args, "output", ROOT / "output"))
        elif args.command == "test":
            return run_tests()
        elif args.command == "serve":
            if not 1 <= args.port <= 65535:
                parser.error("port must be between 1 and 65535")
            serve(args.port, args.host, args.allowed_authorities)
        elif args.command == "audit":
            _show(build_report(read_calls(args.input), load_policy(args.policy)), args.output)
        elif args.command == "benchmark":
            result = run_benchmark(args.calls, args.seed, args.repeats)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            print(f"{result['calls']:,} calls x {result['repeats']} runs; median run {result['total_seconds']:.3f}s; "
                  f"{result['calls_per_second']:,.2f} calls/s; p95 {result['latency_ms']['p95']:.3f} ms")
            print(f"Saved: {args.output.resolve()}")
        return 0
    except (ValidationError, OSError, ValueError) as exc:
        print(f"SignalDesk: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
