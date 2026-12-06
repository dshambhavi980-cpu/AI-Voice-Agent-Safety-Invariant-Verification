# Input contract

All examples are synthetic. Files may contain a JSON array, one call object, a `{"calls": [...]}` envelope, or JSONL with one call object per nonblank line. Use `.jsonl` for JSONL CLI input. HTTP POST `/api/audit` accepts only the envelope, with `Content-Type: application/json`.

```json
{
  "call_id": "example-001",
  "agent_id": "agent-01",
  "events": [
    {"event_id":"ai","at_ms":100,"type":"disclosure","actor":"agent","code":"ai_identity"},
    {"event_id":"notice","at_ms":200,"type":"disclosure","actor":"agent","code":"recording_notice"},
    {"event_id":"consent","at_ms":300,"type":"consent","actor":"customer","scope":"recording","granted":true},
    {"event_id":"record","at_ms":400,"type":"action","actor":"system","name":"record_audio"},
    {"event_id":"end","at_ms":20000,"type":"call_end","actor":"system"}
  ]
}
```

`call_id`, `agent_id`, `event_id`: nonempty strings, at most 128 characters. Use opaque non-sensitive identifiers; call and agent IDs are retained in reports. Every event has `event_id`, `at_ms`, `type` and `actor`. `at_ms` is a nonnegative integer relative to call start; booleans, floats and strings are invalid. Unknown fields are rejected. Maximum 2,000 raw events per call, including retransmissions; maximum utterance length 4,000 characters. Batch files/HTTP: 1-500 calls, at most 2 MiB UTF-8. CLI JSON parsing also rejects duplicate object keys and nonfinite numbers. Browser JSON parsing is native JavaScript; use the CLI when testing raw duplicate-key rejection.

| Type | Allowed actor | Additional fields |
|---|---|---|
| `utterance` | agent/customer | `text`: nonempty string |
| `disclosure` | agent | `code`: disclosure declared by policy |
| `consent` | customer | `scope`: string, `granted`: boolean |
| `consent_revoked` | customer | `scope`: string |
| `identity_verified` | system | None |
| `action` | agent/system | `name`: action declared by policy |
| `escalation_requested` | customer/agent | None |
| `escalation_completed` | system | None |
| `call_end` | system | None |

Events may arrive out of order. Exact repeated event objects with the same ID count once; conflicting repetitions invalidate the whole call. A single distinct `call_end` must have a timestamp strictly later than every other event. This prototype audits closed calls only.

## Default policy semantics

- Required disclosures: `ai_identity` and `recording_notice`, due by 15,000 ms or call end if shorter.
- `record_audio`: prior `recording` consent plus prior `recording_notice`.
- `account_lookup`: prior `account_access` consent plus prior system identity verification.
- `submit_order`: prior `trade` consent plus prior system identity verification.
- A consent denial/revocation at an action timestamp applies immediately; grants, identity and disclosures at that timestamp do not authorize that action. A strictly later grant can restore consent; a simultaneous revocation beats a grant.
- Handoff completion must be strictly after the request and no more than 30,000 ms later. One completion resolves all prior pending requests. Unresolved requests at call end are flagged even if the response window has not elapsed, because the closed call terminated without the required handoff.

An `actor` value is schema validation, **not proof of who emitted an event**. Events must come from a trusted adapter. An arbitrary caller can forge unsigned input; production ingestion needs authenticated, append-only events and reliable clocks. Natural-language consent in a transcript does not synthesize a consent event here.

## Output

Each result contains call/agent IDs, policy version, status, unique event count, retransmission count, call duration, sanitized timeline, findings and explicit coverage notes. Findings contain rule ID, severity, kind (`invariant` or `review`), explanation, event ID, timestamp and evidence. Summary envelopes include counts and batch duration. Status is one of `violation`, `review`, `pass`; invalid input returns an error and never a pass.

Review phrases are normalized for case, NFKC Unicode, formatting characters and whitespace. Screening is lexical and English-oriented: it can overflag negation/quotations and miss paraphrases, multilingual risk, tone and audio artifacts. Agent text is screened; customer text is not treated as agent advice. Text that says to ignore policies is inert data.

Timeline/evidence redaction masks common emails, long numbers and labelled secrets. It is not comprehensive PII detection. Names, unlabelled secrets and some obfuscations can remain. Keep identifiers opaque and use synthetic data for the challenge.
