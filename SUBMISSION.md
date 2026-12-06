# Problem 4 - AI Voice Agent Safety & Invariant Verification

Candidate Name: Aditya Roy

Institution & Roll Identifier: VIT Bhopal University , 23BCY10034

GitHub Repository Link: https://github.com/AdityaRoy999/AI-Voice-Agent-Safety-Invariant-Verification

Target Commit Hash: [Pending final freeze; provide exact SHA to coordinator; see docs/READINESS.md]

## 1. Problem Definition

CallGuard audits closed voice-agent calls for explicit policy violations and language requiring human review. Inputs are transcripts and trusted timestamped instrumentation, not raw audio. This scope and the illustrative policy require coordinator confirmation. The objective is reproducible evidence, not a universal safety or legal-compliance claim.

## 2. Solution Approach with use case

A safety reviewer imports JSON/JSONL calls, filters results and inspects timestamped evidence. Consent, identity, disclosures and escalation are configurable. Offline deterministic checks avoid network variability. Optional AI review runs three specialists independently, shares their assessments for peer discussion, then synthesizes a conclusion. Each reviewer round runs in parallel. Settings accepts a user-selected provider, endpoint, model and any required key. JSON exports include completed AI reviews; CLI produces portable HTML.

## 3. User Interface Design

A responsive dashboard provides a closable sidebar, light/dark themes, borderless cards, custom status/provider menus, a filterable outcome donut, findings, sanitized timelines, policy and measured performance. Status text accompanies color. Keyboard controls and neutral focus indicators support accessibility. Settings starts without a preconfigured AI endpoint, model or key.

## 4. System Architecture & Technical Approach

Standard-library Python validates bounded inputs, deduplicates identical event IDs, rejects conflicts, sorts events, evaluates a per-call state machine, and sanitizes evidence. Dictionary/set state tracks scope-specific consent, identity and disclosures; pending requests track handoff. Positive authorization must strictly precede an action. Unicode/case/whitespace normalization precedes configurable lexical screening. JSON policy separates domain decisions from implementation. Sorting costs O(E log E); pending-request rescans can reach O(E squared), bounded by the event cap.

## 5. Invariants, Concurrency & Edge Conditions

Revocation/denial wins timestamp ties; simultaneous grants do not authorize actions. Required identity/disclosures precede protected actions. Disclosures meet the configured 15-second deadline; escalation completes within 30 seconds and before call end. Exactly one terminal call_end is required. Reordering preserves results; conflicting retries and malformed schemas fail closed. The 108 tests cover rule boundaries, scope, redaction, HTTP, CLI, report escaping and provider adapters. AI review has one active slot, bounded context/timeouts and validated event references; its conclusion cannot downgrade deterministic findings. Keys remain in server memory. Rule audits have independent state; durability and CPU-parallelism are not claimed.

## 6. Empirical Benchmarks & Performance Metrics

On Windows 11, Python 3.13.1, Intel64 Family 6 Model 140, eight logical CPUs: three sequential runs of 100,000 synthetic calls (seed 42, 100 warm-ups, 10.831 mean events/call) achieved 1,277.20-1,688.40 calls/s. The median-throughput run took 74.492 seconds at 1,342.43 calls/s; audit p50/p95/p99 were 0.524/0.938/1.266 ms. Throughput includes generation/counting; latency excludes generation. HTTP, audio/ASR, disk, serialization and AI inference are excluded. Raw methodology is in benchmarks/latest.json. All 108 tests pass locally on Python 3.13.1 and in pinned Python 3.12.16; container tests took 11.799 seconds. Mapped read-only dashboard and browser review/export integration passed. AI integration used a local test provider; live model quality/latency remains unmeasured.

## 7. Trade-Off Analysis & Scalability Limits

Strict schemas and trusted events improve explainability but require an authenticated integration adapter. Lexical screening misses paraphrases and can overflag quotations; independently labelled evaluation is needed. Redaction is best effort, so synthetic data is recommended. At 10x peak throughput, text processing, pending-request scans, CPython CPU work, serialization and retention can bottleneck. Proposed remediation: bounded durable queue partitioned by call ID, process workers, policy-versioned idempotent storage, a pending-request queue, telemetry histograms and backpressure. Daily average capacity does not establish burst capacity or live-call latency.

## 8. AI Assistance Audit Log

OpenAI Codex (GPT-6-based assistant and delegated coding/review agents) assisted implementation and testing. Core audits remain offline; optional provider-configured review calls models only on request. Initial AI redaction missed quoted passwords and digits embedded in identifiers. Boundary review led to quote-aware and contiguous-digit masking with regression tests. An unread-body Windows HTTP reset was also diagnosed and repaired. Details and remaining human checks are in docs/AI_AUDIT.md.
