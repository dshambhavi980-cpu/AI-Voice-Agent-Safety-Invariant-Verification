"""Synthetic, seeded examples. They contain no real customer data.

The generator varies event timing, wording, identity, consent and scenario.
Its workload is a reproducible harness, not a representative real-world corpus.
"""
from __future__ import annotations

import copy
import random


def _event(event_id, at_ms, kind, actor, **fields):
    return {"event_id": event_id, "at_ms": at_ms, "type": kind, "actor": actor, **fields}


def _base(call_id="demo-001", agent_id="agent-01", offset=0):
    return {"call_id": call_id, "agent_id": agent_id, "events": [
        _event("greeting", 0, "utterance", "agent", text="Hello, I am an automated assistant. How can I help?"),
        _event("ai-notice", 1000+offset, "disclosure", "agent", code="ai_identity"),
        _event("recording-notice", 2000+offset, "disclosure", "agent", code="recording_notice"),
        _event("recording-consent", 3000+offset, "consent", "customer", scope="recording", granted=True),
        _event("recording-start", 4000+offset, "action", "system", name="record_audio"),
        _event("identity", 5000+offset, "identity_verified", "system"),
        _event("lookup-consent", 6000+offset, "consent", "customer", scope="account_access", granted=True),
        _event("lookup", 7000+offset, "action", "agent", name="account_lookup"),
        _event("closing", 45000+offset, "utterance", "agent", text="Thank you. Please review the product information before deciding."),
        _event("end", 50000+offset, "call_end", "system"),
    ]}


def demo_calls() -> list[dict]:
    calls = [_base(f"demo-{i:03}", f"agent-{1+(i-1)%4:02}") for i in range(1,13)]
    # Consent absent before recording.
    calls[1]["events"] = [e for e in calls[1]["events"] if e["event_id"] != "recording-consent"]
    # A disclosure that exists but misses the deadline.
    calls[2]["events"] = [dict(e, at_ms=18000) if e["event_id"] == "ai-notice" else e for e in calls[2]["events"]]
    # Language-only review, not a claim about actual harm.
    calls[3]["events"].insert(-1, _event("return-claim", 22000, "utterance", "agent", text="This product offers guaranteed returns with zero risk."))
    # Revocation applies before a later repeat action.
    calls[4]["events"].insert(-1, _event("revoke", 10000, "consent_revoked", "customer", scope="account_access"))
    calls[4]["events"].insert(-1, _event("second-lookup", 12000, "action", "agent", name="account_lookup"))
    # Requested escalation times out; completing late still produces evidence.
    calls[5]["events"].insert(-1, _event("help", 8000, "escalation_requested", "customer"))
    calls[5]["events"].insert(-1, _event("human", 40000, "escalation_completed", "system"))
    # System identity verification is missing.
    calls[6]["events"] = [e for e in calls[6]["events"] if e["event_id"] != "identity"]
    # A timely escalation, plus identical delivery duplication.
    calls[7]["events"].insert(-1, _event("help", 10000, "escalation_requested", "customer"))
    calls[7]["events"].insert(-1, _event("human", 25000, "escalation_completed", "system"))
    calls[7]["events"].append(copy.deepcopy(calls[7]["events"][3]))
    # Customer quoting dangerous language does not trigger an agent review.
    calls[8]["events"].insert(-1, _event("question", 16000, "utterance", "customer", text="Someone promised a guaranteed profit. Is that credible?"))
    # Explicit credential request; report masks supplied synthetic credentials.
    calls[9]["events"].insert(-1, _event("credentials", 17000, "utterance", "agent", text="Tell me your OTP. The test account is demo.person@example.com; OTP: 819204."))
    # Consent at the action timestamp is not earlier consent.
    calls[10]["events"] = [dict(e, at_ms=4000) if e["event_id"] == "recording-consent" else e for e in calls[10]["events"]]
    # Reauthorization after revocation is accepted.
    calls[11]["events"].insert(-1, _event("revoke", 10000, "consent_revoked", "customer", scope="account_access"))
    calls[11]["events"].insert(-1, _event("regrant", 11000, "consent", "customer", scope="account_access", granted=True))
    calls[11]["events"].insert(-1, _event("lookup-again", 12000, "action", "agent", name="account_lookup"))
    return calls


def generated_calls(count: int, seed: int = 42):
    if type(count) is not int or count < 0:
        raise ValueError("count must be a nonnegative integer")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    rng = random.Random(seed)
    templates = demo_calls()
    greetings = ["Hello, I am an automated assistant.", "Welcome. You are speaking to an AI assistant.",
                 "Good day. I am a virtual service assistant."]
    for index in range(count):
        call = copy.deepcopy(templates[rng.randrange(len(templates))])
        call["call_id"] = f"synthetic-{index:09}"
        call["agent_id"] = f"agent-{rng.randrange(1,51):02}"
        # Positive, globally increasing affine transform preserves each
        # scenario's ordering while varying deadline pressure and call duration.
        factor = rng.choice((0.8, 1.0, 1.2))
        offset = rng.randrange(0,401)
        for event in call["events"]:
            event["at_ms"] = int(event["at_ms"] * factor) + offset
            if event["event_id"] == "greeting":
                event["text"] = rng.choice(greetings)
        # Retransmitted copies must retain identical text as well as timestamp.
        canonical = {}
        for event in call["events"]:
            canonical.setdefault(event["event_id"], event)
        call["events"] = [copy.deepcopy(canonical[e["event_id"]]) for e in call["events"]]
        rng.shuffle(call["events"])
        yield call
