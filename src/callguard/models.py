"""Strict input boundaries and conservative report redaction.

Events are trusted instrumentation, not facts inferred from arbitrary speech.
The parser accepts a deliberately small schema so unexpected fields never leak
silently into evidence or become authorization signals.
"""
from __future__ import annotations

import copy
import re
import unicodedata
from typing import Any


class ValidationError(ValueError):
    """Input or policy cannot be audited safely under the declared schema."""


EVENT_FIELDS = {
    "utterance": ({"text"}, {"agent", "customer"}),
    "disclosure": ({"code"}, {"agent"}),
    "consent": ({"scope", "granted"}, {"customer"}),
    "consent_revoked": ({"scope"}, {"customer"}),
    "identity_verified": (set(), {"system"}),
    "action": ({"name"}, {"agent", "system"}),
    "escalation_requested": (set(), {"agent", "customer"}),
    "escalation_completed": (set(), {"system"}),
    "call_end": (set(), {"system"}),
}


def _mapping(value: Any, label: str) -> dict:
    if not isinstance(value, dict):
        raise ValidationError(f"{label} must be an object")
    return value


def _keys(value: dict, expected: set[str], label: str) -> None:
    if set(value) != expected:
        raise ValidationError(f"{label} has missing or unsupported fields")


def _string(value: Any, label: str, limit: int = 128) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValidationError(f"{label} must be a nonempty string of at most {limit} characters")
    if any(unicodedata.category(c) == "Cc" for c in value):
        raise ValidationError(f"{label} must not contain control characters")
    return value


def _integer(value: Any, label: str) -> int:
    if type(value) is not int or value < 0:
        raise ValidationError(f"{label} must be a nonnegative integer")
    return value


def _strings(value: Any, label: str, limit: int = 128) -> list[str]:
    if not isinstance(value, list) or len(value) > 100:
        raise ValidationError(f"{label} must be a list of at most 100 strings")
    for item in value:
        _string(item, label, limit)
    if len(set(value)) != len(value):
        raise ValidationError(f"{label} must not contain duplicates")
    return value


def validate_policy(policy: Any) -> dict:
    p = _mapping(policy, "policy")
    _keys(p, {"version", "name", "required_disclosures", "disclosure_deadline_ms",
              "escalation_deadline_ms", "actions", "review_phrases"}, "policy")
    _string(p["version"], "policy version")
    _string(p["name"], "policy name")
    _strings(p["required_disclosures"], "required_disclosures")
    _integer(p["disclosure_deadline_ms"], "disclosure_deadline_ms")
    _integer(p["escalation_deadline_ms"], "escalation_deadline_ms")
    actions = _mapping(p["actions"], "actions")
    if not actions or len(actions) > 100:
        raise ValidationError("actions must define between 1 and 100 actions")
    for name, action in actions.items():
        _string(name, "action name")
        _mapping(action, "action policy")
        _keys(action, {"consent_scope", "identity_required", "disclosures"}, "action policy")
        _string(action["consent_scope"], "consent_scope")
        if type(action["identity_required"]) is not bool:
            raise ValidationError("identity_required must be a boolean")
        _strings(action["disclosures"], "action disclosures")
    phrases = _mapping(p["review_phrases"], "review_phrases")
    if len(phrases) > 100:
        raise ValidationError("review_phrases has too many categories")
    for category, values in phrases.items():
        _string(category, "review category")
        _strings(values, "review phrases", 256)
    return p


def validate_call(call: Any, policy: dict) -> tuple[list[dict], int]:
    """Return a detached, deduplicated event timeline and retransmit count."""
    call = _mapping(call, "call")
    _keys(call, {"call_id", "agent_id", "events"}, "call")
    _string(call["call_id"], "call_id")
    _string(call["agent_id"], "agent_id")
    events = call["events"]
    if not isinstance(events, list) or not 1 <= len(events) <= 2000:
        raise ValidationError("events must be a list containing 1 to 2000 entries")
    known_disclosures = set(policy["required_disclosures"])
    for action in policy["actions"].values():
        known_disclosures.update(action["disclosures"])
    seen: dict[str, dict] = {}
    duplicates = 0
    for index, event in enumerate(events):
        label = f"event at position {index}"
        _mapping(event, label)
        kind = event.get("type")
        if not isinstance(kind, str) or kind not in EVENT_FIELDS:
            raise ValidationError(f"{label} has an unsupported type")
        fields, actors = EVENT_FIELDS[kind]
        _keys(event, {"event_id", "at_ms", "type", "actor"} | fields, label)
        _string(event["event_id"], "event_id")
        _integer(event["at_ms"], "at_ms")
        if not isinstance(event["actor"], str) or event["actor"] not in actors:
            raise ValidationError(f"{label} has an invalid actor for its type")
        if kind == "utterance":
            if not isinstance(event["text"], str) or not event["text"].strip() or len(event["text"]) > 4000:
                raise ValidationError("utterance text must contain 1 to 4000 characters")
        elif kind == "disclosure":
            _string(event["code"], "disclosure code")
            if event["code"] not in known_disclosures:
                raise ValidationError(f"{label} has an unknown disclosure code")
        elif kind in {"consent", "consent_revoked"}:
            _string(event["scope"], "consent scope")
            if kind == "consent" and type(event["granted"]) is not bool:
                raise ValidationError("consent granted must be a boolean")
        elif kind == "action":
            _string(event["name"], "action name")
            if event["name"] not in policy["actions"]:
                raise ValidationError(f"{label} has an unknown action")
        key = event["event_id"]
        if key in seen:
            if seen[key] != event:
                raise ValidationError("Conflicting events share an event_id")
            duplicates += 1
        else:
            seen[key] = copy.deepcopy(event)
    ordered = sorted(seen.values(), key=lambda e: (e["at_ms"], e["event_id"]))
    ends = [e for e in ordered if e["type"] == "call_end"]
    if len(ends) != 1:
        raise ValidationError("A closed call must contain exactly one distinct call_end event")
    if any(e["at_ms"] >= ends[0]["at_ms"] for e in ordered if e["type"] != "call_end"):
        raise ValidationError("call_end must be strictly after every other event")
    return ordered, duplicates


def normalize_text(text: str) -> str:
    """Normalize common formatting obfuscation without changing input facts."""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return " ".join(text.split())


_EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[\w-]+", re.UNICODE)
_NUMBER = re.compile(r"(?<!\w)(?:\+?\d[\s().-]*){6,}\d(?!\w)")
_CONTIGUOUS_NUMBER = re.compile(r"\d{7,}")
_SECRET = re.compile(
    r"\b(password|passcode|pin|otp|one[ -]time[ -](?:password|code)|api[ _-]?key|secret|token)"
    r"(\s*(?::|=|\bis\b)\s*|\s+)[\"']?([\w@!#$%^&*.+/-]+)[\"']?", re.IGNORECASE
)


def redact(text: str) -> str:
    """Best-effort email, long-number and labelled-secret masking.

    This is a conservative display filter, not a comprehensive PII detector.
    Free-form names, addresses and unlabelled secrets can remain.
    """
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = _EMAIL.sub("[EMAIL REDACTED]", text)
    text = _SECRET.sub(lambda m: m[1] + ": [SECRET REDACTED]", text)
    text = _NUMBER.sub("[NUMBER REDACTED]", text)
    return _CONTIGUOUS_NUMBER.sub("[NUMBER REDACTED]", text)


def sanitized_event(event: dict) -> dict:
    return {key: redact(value) if isinstance(value, str) else value for key, value in event.items()}
