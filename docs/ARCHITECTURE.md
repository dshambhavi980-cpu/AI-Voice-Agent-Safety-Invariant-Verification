# Architecture and technical defense

## Workload and trust boundary

Problem 4 is treated as a validation framework for existing voice agents. Inputs are closed-call transcripts plus trusted instrumentation; outputs are reproducible audit findings. No external API or model is required for rule auditing, the evaluator demo or tests. Optional AI review is a separate, explicitly invoked dashboard action and does not change the deterministic engine. Policies are illustrative safety checks, not an assertion about applicable law.

## State machine

Validation checks exact schemas before deriving state. An event-ID dictionary removes identical retransmissions and rejects conflicts. Sorting produces a canonical `(at_ms, event_id)` sequence. The engine groups equal timestamps, evaluates actions against strictly earlier positive state, applies immediate revocations, then makes positive authorizations available for later timestamps. Revocations beat simultaneous grants. This avoids authorization changing with arbitrary event IDs at timestamp ties.

Per-call state includes active consent by scope, prior disclosures, identity verification and pending handoff requests. Deadline comparisons are inclusive. Final results sort findings deterministically; no wall clock appears inside `audit_call`. Report envelopes separately record run time and generation time. Caller-owned objects are not mutated.

Structured checks are exact **relative to supplied facts and configured policy**. The engine cannot prove the disclosure was actually spoken or a forged consent event authentic. An instrumentation adapter must be authenticated and auditable in a production integration.

## Complexity and concurrency

For E events, sorting is O(E log E), deduplication/state traversal O(E), and deep copies/redaction are proportional to input text. Lexical screening scales with utterance length and configured phrase count. The current pending-handoff list may be revisited by multiple completion events (O(E squared) worst case), bounded by the 2,000-event cap; a timestamp-ordered queue is the next optimization for pathological histories. Policies are validated at the API boundary and currently again for explicit per-call use; this favors simplicity over maximum throughput.

Core audits have no shared mutable call state. The local HTTP server uses threads with independent request state; CPython's GIL means this is not CPU-parallel scaling. It does not persist work, enforce a global audit concurrency ceiling, provide a durable queue, or promise continuous auditing. Optional AI review has its own one-review semaphore and rejects additional active reviews rather than building an unbounded queue. The benchmark deliberately uses sequential rule execution, one result at a time; it retains scalar latency samples for exact percentiles and excludes AI inference.

## Optional AI review

`ai_review.py` implements three stages over a single validated call. Stage one sends the sanitized audit and active policy to three specialist roles concurrently: policy, conversation and evidence. Stage two sends the same context plus all initial assessments to all three reviewers concurrently so they can challenge unsupported claims and disagreements. Stage three makes one synthesis request using both rounds. Seven actual provider requests are required (3 + 3 + 1); independent calls within a round overlap, while later rounds depend on earlier results. Compact structured responses reduce output size. No live provider latency or quality claim is made.

The server recomputes the authoritative deterministic audit from the original call before sanitizing provider context. This avoids redaction changing the outcome of lexical checks. The sanitized context is capped at 64 KiB, each provider call has a 12-second timeout, and the review has a 36-second deadline. A single active review slot bounds provider fan-out. Settings starts without a provider connection, model or key. Users can configure OpenAI-compatible services, including Groq, OpenRouter and Ollama, or native Anthropic and Gemini APIs. Remote endpoints require HTTPS; HTTP is restricted to loopback for local models. Redirects and inherited proxies are disabled.

Provider results must match the declared JSON shape, allowed verdicts, text and list bounds, and event references from the supplied timeline. Provider text is sanitized before returning it. The final conclusion cannot downgrade deterministic `violation` or `review` findings. Transcripts, identifiers and peer outputs are explicitly treated as untrusted data in prompts and have no tool or code execution capability. Prompt instructions reduce injection risk but do not establish model correctness; model conclusions remain supplementary evidence for review.

Connection settings and API keys exist only in an atomic process-local settings object. Public settings responses expose connection configuration, never the credential. Keys are not stored in files or browser storage, are removed on server restart, and can be cleared from Settings. A loopback local model connection can omit a key. Failure responses do not echo provider bodies or credentials. The default rule path remains usable without a key or network.

The browser retains original source calls in memory so a review can use the same facts as the rule audit. Replacing the dataset discards those sources and clears review state. In-flight browser requests are cancelled on selection or dataset changes, and generation checks prevent stale responses from replacing a newer result. Completed reviews are attached to the in-memory report under `ai_reviews` for JSON export. Theme and sidebar preferences alone use browser local storage.

## Honest language coverage

Exact event checks and lexical review signals have different evidentiary strength. A phrase match creates a human-review finding, not a mathematically proven semantic violation. NFKC/case/whitespace/format normalization handles common obfuscation. No classifier accuracy is invented from a generator whose templates are known to the engine's authors. Real precision/recall would require an independently labelled corpus, disjoint scenario families, multiple languages and audio/ASR error conditions.

## Tenfold scale

100,000 calls/day averages 1.16 calls/s; one million/day averages 11.57 calls/s. These averages do not establish burst capacity or a live-call SLA. The saved synthetic audit rate has substantial average-rate headroom, but increasing text size, review phrases, pending requests, report retention, HTTP concurrency and storage can dominate.

At 10x measured peak throughput, use authenticated ingestion into a durable partitioned queue, partition by call ID, enforce a watermark/closed-call boundary, process calls across isolated workers, and persist idempotent results keyed by call ID + input hash + policy version. Keep canonical ordering and fail-closed validation in each worker. Use per-request resource budgets, bounded queues, retry/dead-letter handling, durable policy snapshots and encrypted storage. Replace exact latency samples with a bounded histogram for sustained service telemetry. Benchmark end-to-end including serialization and storage before stating capacity.

## Local web boundary

Only explicit static assets are served. Host/Origin checks limit browser cross-origin requests and rebinding. Input size/count caps and socket timeouts bound individual requests; duplicate JSON keys are rejected by the server parser. Errors do not reflect submitted secrets. The dashboard uses DOM textContent, including AI summaries and disagreements; portable HTML escapes user text. The dashboard includes keyboard-operated status selection, a filterable outcome donut, a closable sidebar with mobile focus handling, and paired light/dark semantic color tokens. Cards use surface contrast without decorative borders or status chips. The default server binds to loopback; container binding uses an explicit local authority allowlist. This is a local demonstration server.

## Demo defense script

1. `python run.py demo`: tests, finite execution, inspect JSON/HTML artifacts.
2. Start dashboard; inspect demo-002 (recording without consent).
3. Inspect demo-005 (revoked consent), demo-011 (same-time grant) and demo-012 (restored consent).
4. Inspect demo-010: review evidence and timeline mask the synthetic OTP/email.
5. Show policy file and change a deadline using a separate example policy through CLI.
6. Show saved benchmark methodology and why it does not measure audio capacity or semantic recall.
7. Explain absent production parts: live adapters, authenticated events, durable ingestion, broader language evaluation and actual coordinator data.
8. Optionally configure a provider, endpoint, model and any required key in Settings, run the three-stage review, inspect reviewer disagreements and export the AI result. Keep live AI timing separate from the rule benchmark.
