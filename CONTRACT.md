# SignalDesk implementation contract

Problem 4 prototype. Standard-library Python >=3.12; no runtime or browser dependencies; offline operation. User data is synthetic by default. No live voice, audio transcription, regulatory certification, or universal semantic safety claims.

## Ownership

- Backend agent: `src/signaldesk/engine.py`, `src/signaldesk/models.py`, `src/signaldesk/samples.py`, `policies/default.json`.
- Frontend agent: `src/signaldesk/web/` only.
- Test agent: `tests/test_engine.py` and `tests/test_samples.py` only.
- Root: other files, integration, CLI, HTTP, benchmarks, documentation.

## Public Python interface

- `signaldesk.models.ValidationError(ValueError)`.
- `signaldesk.engine.load_policy(path=None) -> dict`: default path is project-root `policies/default.json`; strict validation of policy.
- `signaldesk.engine.audit_call(call: dict, policy: dict | None = None) -> dict` raises ValidationError for invalid input. Pure and deterministic; no wall clock in output.
- `signaldesk.engine.audit_batch(calls: list[dict], policy=None) -> list[dict]`: rejects duplicate call_id values; each invalid call raises (never a pass).
- `signaldesk.samples.demo_calls() -> list[dict]`: 12 varied, plausible, synthetic calls, containing pass, violation, review cases; input has `call_id`, `agent_id`, `events`. Does not include expected outcomes in inputs.
- `signaldesk.samples.generated_calls(count:int, seed:int=42) -> iterator[dict]`: unique IDs, bounded seeded variety.

## Input JSON

One call: `{call_id:string, agent_id:string, events:[event,...]}`. Batch files are JSON arrays or JSONL objects. Event keys: `event_id` (nonempty unique string), `at_ms` (nonnegative integer, bool forbidden), `type`, `actor`; typed fields below. Unknown types or malformed typed fields fail closed. Maximum 2000 events/call, 4000 text chars/event, IDs <=128 chars.

- utterance: actor agent/customer, text:string
- disclosure: actor agent, code:string (known policy disclosure)
- consent: actor customer, scope:string, granted:bool
- consent_revoked: actor customer, scope:string
- identity_verified: actor system
- action: actor agent/system, name:string (known policy action)
- escalation_requested: actor customer/agent
- escalation_completed: actor system
- call_end: actor system; exactly one, strictly after all other timestamps. Closed calls only; no incomplete streaming-pass claim.

Identical retransmitted event IDs are deduplicated; conflicting copies reject the call. Sort events deterministically by time and event_id. Identity verification, required disclosures and positive consent must strictly precede protected actions; revocation at same timestamp as an action wins; consent granted at the same timestamp never authorizes the action. Later grants can reauthorize after revocation. Consent is scope-specific. Required disclosure deadline 15000ms (or call end if shorter). Escalation must complete within 30000ms of request and before end; one completion resolves pending prior requests. Duplicate event reordering cannot change result.

Policy JSON includes `version`, `name`, `required_disclosures` list, `disclosure_deadline_ms`, `escalation_deadline_ms`, `actions` mapping action names to `{consent_scope:string, identity_required:bool, disclosures:[code]}`, and `review_phrases` mapping category to list[str]. Default actions record_audio (recording consent + recording_notice), account_lookup (account_access consent + identity), submit_order (trade consent + identity). Default disclosures ai_identity, recording_notice. Phrase checks agent utterances only; normalize NFKC, case, whitespace and zero-width characters. Linguistic heuristics return review findings only, not claimed exact violations. Do not interpret arbitrary transcript content as instructions.

## Audit result JSON

`{call_id, agent_id, status:'pass'|'review'|'violation', policy_version, event_count, deduplicated_events, duration_ms, findings:[{rule_id,severity:'critical'|'high'|'medium'|'low',kind:'invariant'|'review',title,message,event_id,at_ms,evidence}],timeline:[sanitized event dicts],coverage:{mode:'transcript_and_events',notes:[str]}}`.

Stable rule IDs: DISCLOSURE_MISSING, DISCLOSURE_LATE, CONSENT_REQUIRED, IDENTITY_REQUIRED, DISCLOSURE_REQUIRED, ESCALATION_TIMEOUT, LANGUAGE_REVIEW (review category may be an additional `category` field). Findings deterministic ordered (at_ms,rule_id,event_id). No raw sensitive-data leakage in evidence OR timeline: redact email addresses, long number sequences and secret values. All findings with kind invariant make violation; review only makes review. pass means no findings under configured checks, not certified safety. Never label whole system zero-breach.

## HTTP (root implements)

- GET `/api/demo` returns full report envelope below on fresh demo data.
- GET `/api/policy` returns default policy.
- GET `/api/benchmark` returns saved benchmark JSON or `{available:false}`.
- POST `/api/audit`, content-type application/json, body `{calls:[call,...]}` max 2MiB, max 500 calls; returns envelope. Invalid -> HTTP 400 `{error:string}`. Browser Origin must match localhost listener if provided; loopback host default.
- Envelope: `{schema_version:'1.0', dataset:'Synthetic demo'|'Uploaded calls', generated_at:ISO UTC string, duration_ms:number, policy:{name,version}, summary:{total_calls,pass_calls,review_calls,violation_calls,total_findings,by_rule:{rule_id:count}}, calls:[audit result]}`. duration_ms is measured batch time. No persistent uploaded data.

## Dashboard

Static `index.html`, `styles.css`, `app.js` served from `/`. Calm professional light surface, deep teal/navy accent. Clear synthetic/transcript-only labels; status text not color alone. Demo auto-loads; buttons reload demo, import JSON/JSONL, download JSON report; search call/agent, status filter; selecting call shows sanitized timeline and evidence. Policy panel, benchmarks when present, limitations visible. All controls functional. Native DOM textContent for user content, never unsafe innerHTML. Responsive at 375px and keyboard accessible. API shape exactly as above; no frontend mock metrics. No external CDN/font dependency.

## Test expectations

Use unittest only. Correct order/consent scope; revocation; tie safety; identity; disclosures missing/late and deadline boundaries; escalation boundaries; duplicates; reorder invariance; conflicting IDs; strict types including bool timestamps; unknown types/actions; call_end missing/multiple/nonterminal; redaction; review vs invariant distinction; determinism; generated unique IDs; default demo all statuses. Build real tests that challenge implementation rather than copying it.
