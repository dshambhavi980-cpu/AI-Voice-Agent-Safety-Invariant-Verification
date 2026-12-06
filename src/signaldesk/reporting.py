"""Report envelopes and escaped, portable HTML reports."""

from collections import Counter
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
from time import perf_counter

from .engine import audit_batch, load_policy


def build_report(calls, policy=None, *, dataset="Uploaded calls"):
    policy = load_policy() if policy is None else policy
    started = perf_counter()
    results = audit_batch(calls, policy)
    elapsed = (perf_counter() - started) * 1000
    statuses = Counter(call["status"] for call in results)
    rules = Counter(f["rule_id"] for call in results for f in call["findings"])
    return {
        "schema_version": "1.0",
        "dataset": dataset,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "duration_ms": round(elapsed, 3),
        "policy": {"name": policy["name"], "version": policy["version"]},
        "summary": {
            "total_calls": len(results),
            "pass_calls": statuses["pass"],
            "review_calls": statuses["review"],
            "violation_calls": statuses["violation"],
            "total_findings": sum(rules.values()),
            "by_rule": dict(sorted(rules.items())),
        },
        "calls": results,
    }


def html_report(report):
    e = lambda value: escape(str(value), quote=True)
    s = report["summary"]
    cards = "".join(
        f'<div class="metric"><b>{s[key]:,}</b><span>{label}</span></div>'
        for key, label in (("total_calls", "Calls audited"), ("violation_calls", "With violations"),
                           ("review_calls", "Need review"), ("pass_calls", "No findings"))
    )
    calls = []
    for call in report["calls"]:
        findings = "".join(
            f'<li><strong>{e(f["rule_id"])}</strong> <span class="pill">{e(f["kind"])}</span>'
            f'<p>{e(f["message"])}</p><blockquote>{e(f["evidence"])}</blockquote>'
            f'<small>Event {e(f["event_id"])} / {e(f["at_ms"])} ms</small></li>'
            for f in call["findings"]
        ) or "<li>No findings under the configured checks. This is not a safety certification.</li>"
        timeline = "".join(
            f'<tr><td>{e(event["at_ms"])}</td><td>{e(event["actor"])}</td>'
            f'<td>{e(event["type"])}</td><td><code>{e(json.dumps(event, ensure_ascii=False))}</code></td></tr>'
            for event in call["timeline"]
        )
        calls.append(
            f'<details><summary><b>{e(call["call_id"])}</b> / {e(call["agent_id"])}'
            f' <span class="pill">{e(call["status"])}</span></summary><ul>{findings}</ul>'
            '<div class="table-wrap"><table><caption>Sanitized event timeline</caption><thead>'
            '<tr><th>Time (ms)</th><th>Actor</th><th>Type</th><th>Event</th></tr></thead>'
            f'<tbody>{timeline}</tbody></table></div></details>'
        )
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SignalDesk audit report</title>
<style>body{{font:16px/1.6 system-ui,sans-serif;color:#182c35;background:#f5f7f7;margin:0}}main{{max-width:1100px;margin:auto;padding:40px 24px}}h1{{font-size:36px;margin:12px 0}}.eyebrow{{color:#006c67;font-weight:700;letter-spacing:.1em}}.metrics{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:16px;margin:28px 0}}.metric,details,.notice{{background:white;border:1px solid #d8e2e3;border-radius:12px;padding:20px}}.metric b{{display:block;font-size:32px}}.metric span,small{{color:#4b636f}}details{{margin:14px 0}}summary{{cursor:pointer;min-height:32px}}.pill{{font-size:12px;font-weight:700;border:1px solid #b7c9cd;padding:4px 9px;border-radius:20px}}blockquote{{border-left:3px solid #c4d5d9;padding-left:16px;margin-left:0;overflow-wrap:anywhere}}li{{padding:12px 0}}.table-wrap{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;text-align:left}}td,th{{padding:10px;border-bottom:1px solid #d8e2e3;vertical-align:top}}code{{white-space:pre-wrap;overflow-wrap:anywhere}}:focus-visible{{outline:3px solid #007c78;outline-offset:4px}}@media print{{details{{break-inside:avoid}}}}</style></head>
<body><main><span class="eyebrow">SIGNALDESK / SAFETY AUDIT</span><h1>Evidence you can inspect.</h1>
<p>{e(report["dataset"])} · Policy {e(report["policy"]["version"])} · {e(report["generated_at"])}</p>
<div class="metrics">{cards}</div><div class="notice"><b>Coverage:</b> closed-call transcripts and structured events only. Language matches request human review. Event checks depend on authentic upstream events. Redaction is best effort; use synthetic data. No audio analysis, legal compliance determination, or universal safety guarantee.</div>
<h2>Call findings</h2>{''.join(calls)}</main></body></html>'''


def write_report(report, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / "report.json"
    html_path = directory / "report.html"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    html_path.write_text(html_report(report), encoding="utf-8")
    return json_path, html_path
