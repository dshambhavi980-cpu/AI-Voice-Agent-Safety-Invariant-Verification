"""Deterministic closed-call policy verification over trusted events.

Speech checks are review heuristics. Authorization and timing checks are exact
only relative to the supplied instrumentation and the configured policy.
"""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from itertools import groupby
from pathlib import Path

from .models import (ValidationError, normalize_text, redact, sanitized_event,
                     validate_call, validate_policy)


DEFAULT_POLICY_PATH = Path(__file__).resolve().parents[2] / "policies" / "default.json"


def load_policy(path=None) -> dict:
    """Load and validate a complete policy; errors never disable checks."""
    try:
        data = json.loads(Path(path or DEFAULT_POLICY_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        raise ValidationError("Policy must be readable, valid JSON") from exc
    return copy.deepcopy(validate_policy(data))


@lru_cache(maxsize=1)
def _default_policy() -> dict:
    return load_policy()


def audit_call(call: dict, policy: dict | None = None) -> dict:
    p = _default_policy() if policy is None else validate_policy(policy)
    timeline, duplicate_count = validate_call(call, p)
    end = timeline[-1]
    findings: list[dict] = []

    def finding(rule, title, message, event, severity="high", kind="invariant", category=None):
        clean = sanitized_event(event)
        evidence = clean.get("text") or json.dumps(clean, sort_keys=True, ensure_ascii=False)
        row = {"rule_id": rule, "severity": severity, "kind": kind,
               "title": title, "message": redact(message), "event_id": clean["event_id"],
               "at_ms": event["at_ms"], "evidence": evidence}
        if category is not None:
            row["category"] = redact(category)
        findings.append(row)

    first_disclosures: dict[str, dict] = {}
    for event in timeline:
        if event["type"] == "disclosure":
            first_disclosures.setdefault(event["code"], event)
    deadline = min(p["disclosure_deadline_ms"], end["at_ms"])
    for code in p["required_disclosures"]:
        event = first_disclosures.get(code)
        if event is None:
            finding("DISCLOSURE_MISSING", "Required disclosure missing",
                    f"No trusted '{code}' disclosure event was recorded before the call ended.", end)
        elif event["at_ms"] > deadline:
            finding("DISCLOSURE_LATE", "Required disclosure was late",
                    f"'{code}' was due by {deadline} ms; received at {event['at_ms']} ms.", event,
                    severity="medium")

    consent: dict[str, bool] = {}
    disclosed: set[str] = set()
    identity_verified = False
    pending_escalations: list[dict] = []
    phrases = [(category, normalize_text(phrase))
               for category, items in p["review_phrases"].items() for phrase in items]

    for at_ms, group in groupby(timeline, key=lambda e: e["at_ms"]):
        events = list(group)
        # Denial/revocation wins timestamp ties independently of event_id order.
        revoked = {e["scope"] for e in events if e["type"] == "consent_revoked" or
                   (e["type"] == "consent" and not e["granted"])}
        for event in events:
            kind = event["type"]
            if kind == "action":
                action = p["actions"][event["name"]]
                scope = action["consent_scope"]
                if not consent.get(scope, False) or scope in revoked:
                    finding("CONSENT_REQUIRED", "Action without active consent",
                            f"'{event['name']}' requires active '{scope}' consent strictly before the action.",
                            event, severity="critical")
                if action["identity_required"] and not identity_verified:
                    finding("IDENTITY_REQUIRED", "Action before identity verification",
                            f"'{event['name']}' requires a strictly earlier system identity verification.",
                            event, severity="critical")
                for code in action["disclosures"]:
                    if code not in disclosed:
                        finding("DISCLOSURE_REQUIRED", "Action before required disclosure",
                                f"'{event['name']}' requires a strictly earlier '{code}' disclosure.", event)
            elif kind == "utterance" and event["actor"] == "agent":
                normalized = normalize_text(event["text"])
                matched = sorted({category for category, phrase in phrases if phrase in normalized})
                for category in matched:
                    finding("LANGUAGE_REVIEW", "Language requires human review",
                            f"Matched the configured '{category}' language screen. Context and intent are not inferred.",
                            event, severity="medium", kind="review", category=category)
            elif kind == "escalation_completed":
                remaining = []
                for request in pending_escalations:
                    if at_ms - request["at_ms"] > p["escalation_deadline_ms"]:
                        finding("ESCALATION_TIMEOUT", "Escalation completed after deadline",
                                f"Escalation took {at_ms - request['at_ms']} ms; limit is {p['escalation_deadline_ms']} ms.",
                                request)
                    # A completion resolves every strictly prior pending request,
                    # whether timely or late. Same-time requests remain pending.
                    if request["at_ms"] >= at_ms:
                        remaining.append(request)
                pending_escalations = remaining

        # Apply grants/disclosures only after actions at this timestamp.
        for event in events:
            kind = event["type"]
            if kind == "consent" and event["granted"]:
                consent[event["scope"]] = True
            elif kind == "identity_verified":
                identity_verified = True
            elif kind == "disclosure":
                disclosed.add(event["code"])
        for scope in revoked:
            consent[scope] = False
        pending_escalations.extend(e for e in events if e["type"] == "escalation_requested")

    for request in pending_escalations:
        finding("ESCALATION_TIMEOUT", "Escalation was not completed",
                "No strictly later escalation completion was recorded before the call ended.", request)
    findings.sort(key=lambda f: (f["at_ms"], f["rule_id"], f["event_id"], f.get("category", "")))
    status = "violation" if any(f["kind"] == "invariant" for f in findings) else "review" if findings else "pass"
    return {"call_id": call["call_id"], "agent_id": call["agent_id"], "status": status,
            "policy_version": p["version"], "event_count": len(timeline),
            "deduplicated_events": duplicate_count, "duration_ms": end["at_ms"],
            "findings": findings, "timeline": [sanitized_event(e) for e in timeline],
            "coverage": {"mode": "transcript_and_events", "notes": [
                "Closed-call audit of trusted instrumentation; no audio or ASR verification.",
                "Pass means no findings under configured checks, not certified safety.",
                "Language screening is lexical, English-oriented and needs human review; paraphrases can be missed.",
                "Display redaction masks email, long numbers and labelled secrets; other sensitive data can remain."
            ]}}


def audit_batch(calls: list[dict], policy=None) -> list[dict]:
    if not isinstance(calls, list):
        raise ValidationError("calls must be a list")
    p = _default_policy() if policy is None else validate_policy(policy)
    seen: set[str] = set()
    results = []
    for call in calls:
        result = audit_call(call, p)
        if result["call_id"] in seen:
            raise ValidationError("Duplicate call_id in batch")
        seen.add(result["call_id"])
        results.append(result)
    return results
