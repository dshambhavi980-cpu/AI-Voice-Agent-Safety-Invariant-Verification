"""Measured, seeded workload benchmarks; never a real-world accuracy claim."""

from collections import Counter
from datetime import datetime, timezone
import math
import os
import platform
from statistics import mean, stdev
from time import perf_counter

from .engine import audit_call
from .samples import generated_calls


def _percentile(sorted_values, percent):
    return sorted_values[max(0, math.ceil(percent * len(sorted_values)) - 1)]


def run_benchmark(count=100000, seed=42, repeats=3):
    if type(count) is not int or not 1 <= count <= 1000000:
        raise ValueError("count must be between 1 and 1,000,000")
    if type(repeats) is not int or not 1 <= repeats <= 10:
        raise ValueError("repeats must be between 1 and 10")
    for call in generated_calls(100, seed):
        audit_call(call)
    runs = []
    for _ in range(repeats):
        latencies = []
        statuses = Counter()
        findings = 0
        events = 0
        source = generated_calls(count, seed)
        started = perf_counter()
        for call in source:
            before = perf_counter()
            result = audit_call(call)
            latencies.append((perf_counter() - before) * 1000)
            statuses[result["status"]] += 1
            findings += len(result["findings"])
            events += result["event_count"]
        seconds = perf_counter() - started
        latencies.sort()
        runs.append({
            "calls": count,
            "total_seconds": round(seconds, 6),
            "calls_per_second": round(count / seconds, 2),
            "latency_ms": {"p50": round(_percentile(latencies, .5), 6),
                           "p95": round(_percentile(latencies, .95), 6),
                           "p99": round(_percentile(latencies, .99), 6),
                           "max": round(latencies[-1], 6)},
            "summary": {"pass_calls": statuses["pass"], "review_calls": statuses["review"],
                        "violation_calls": statuses["violation"], "total_findings": findings},
            "events": events,
        })
    rates = [r["calls_per_second"] for r in runs]
    # A descriptive spread across repeated runs, not a confidence interval.
    representative = sorted(runs, key=lambda r: r["calls_per_second"])[len(runs) // 2]
    return {
        "available": True, "generated_at": datetime.now(timezone.utc).isoformat(),
        "calls": count, "seed": seed, "repeats": repeats,
        "total_seconds": representative["total_seconds"],
        "calls_per_second": representative["calls_per_second"],
        "latency_ms": representative["latency_ms"], "summary": representative["summary"],
        "rate_statistics": {"mean": round(mean(rates), 2),
                            "stddev": round(stdev(rates), 2) if repeats > 1 else 0,
                            "min": min(rates), "max": max(rates)},
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "processor": platform.processor() or "not reported", "cpu_count": os.cpu_count(),
                        "execution": "single process, sequential closed-call audits", "timer": "perf_counter"},
        "dataset": {"source": "seeded synthetic scenarios", "mean_events_per_call": round(representative["events"] / count, 3),
                    "notes": ["12 scenario families; varied timestamps and text; fixed seed per repeat.",
                              "Not a representative customer-call or independently labelled speech corpus."]},
        "methodology": {"warmup_calls": 100, "latency": "validation + policy checks + sanitized result construction; excludes generator",
                        "throughput": "includes synthetic generation and result counting; excludes HTTP, browser, report serialization and disk",
                        "percentiles": "nearest rank", "representative_run": "median throughput run",
                        "retained_results": "one call at a time; scalar latency samples retained for exact percentiles"},
        "runs": runs,
        "limitations": ["Measures offline event auditing, not 100,000 simultaneous calls or live streaming reliability.",
                        "No audio, ASR, LLM inference, storage, HTTP, or network latency included.",
                        "No real-world semantic precision/recall or universal safety guarantee is established.",
                        "Generated workload is bounded and small per call; longer transcripts cost more.",
                        "Repeated-run spread describes this host only; it is not statistical validation across deployments."]
    }
