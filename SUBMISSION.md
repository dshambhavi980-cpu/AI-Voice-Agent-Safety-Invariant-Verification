# Problem 4 - AI Voice Agent Safety & Invariant Verification

Candidate Name: Shambhavi Dubey

Institution & Roll Identifier: VIT Bhopal University , 23BAI10405

GitHub Repository Link: https://github.com/dshambhavi980-cpu/AI-Voice-Agent-Safety-Invariant-Verification

Target Commit Hash: [Pending final freeze; provide exact SHA to coordinator; see docs/READINESS.md]

## 1. Problem Definition

SignalDesk examines completed voice-agent calls for explicit policy violations and language that needs human review. It accepts transcripts and trusted timestamped instrumentation rather than raw audio. The coordinator must confirm this scope and the illustrative policy. The goal is to provide reproducible evidence without claiming universal safety or legal compliance.

## 2. Solution Approach with use case

A safety reviewer can import calls in JSON/JSONL format, filter the results and inspect timestamped evidence. Consent, identity, disclosures and escalation are configurable. Deterministic checks run offline to avoid network variability. Optional AI review begins with three independent specialists, shares their assessments for peer discussion, and then combines them into a conclusion. Each reviewer round runs in parallel. Settings lets the user choose a provider, endpoint, model and any required key. JSON exports contain completed AI reviews, while the CLI generates portable HTML.

## 3. User Interface Design

The responsive dashboard includes a closable sidebar, light/dark themes, borderless cards, custom status/provider menus and a filterable outcome donut. It also presents findings, sanitized timelines, policy and measured performance. Text labels accompany status colors, with keyboard controls and neutral focus indicators supporting accessibility. No AI endpoint, model or key is preconfigured in Settings.

## 4. System Architecture & Technical Approach

Using Python's standard library, the system validates bounded inputs, deduplicates identical event IDs, rejects conflicts, sorts events, evaluates a per-call state machine and sanitizes evidence. Dictionaries and sets track scope-specific consent, identity and disclosures, while pending requests track handoff. Positive authorization must strictly precede an action. Configurable lexical screening follows Unicode, case and whitespace normalization. A JSON policy keeps domain decisions separate from implementation. Sorting costs O(E log E); rescanning pending requests can reach O(E squared), bounded by the event cap.

## 5. Invariants, Concurrency & Edge Conditions

Revocation or denial takes priority when timestamps tie, and simultaneous grants cannot authorize actions. Required identity checks and disclosures must precede protected actions. Disclosures meet the configured 15-second deadline; escalation completes within 30 seconds and before call end. Exactly one terminal call_end is required. Reordering preserves results, while conflicting retries and malformed schemas fail closed. The 108 tests cover rule boundaries, scope, redaction, HTTP, CLI, report escaping and provider adapters. AI review permits one active slot, limits context and timeouts, and validates event references; its conclusion cannot downgrade deterministic findings. Keys remain in server memory. Each rule audit maintains independent state; durability and CPU-parallelism are not claimed.

## 6. Empirical Benchmarks & Performance Metrics

Three sequential runs of 100,000 synthetic calls on Windows 11 with Python 3.13.1, Intel64 Family 6 Model 140 and eight logical CPUs achieved 1,277.20-1,688.40 calls/s (seed 42, 100 warm-ups, 10.831 mean events/call). The median-throughput run took 74.492 seconds at 1,342.43 calls/s; audit p50/p95/p99 were 0.524/0.938/1.266 ms. Throughput includes generation and counting, whereas latency excludes generation. HTTP, audio/ASR, disk, serialization and AI inference are excluded. Raw methodology is recorded in benchmarks/latest.json. All 108 tests pass locally on Python 3.13.1 and in pinned Python 3.12.16; container tests took 11.799 seconds. The mapped read-only dashboard and browser review/export integration checks passed. AI integration was tested with a local test provider; live model quality and latency remain unmeasured.

## 7. Trade-Off Analysis & Scalability Limits

Strict schemas and trusted events make findings easier to explain, but require an authenticated integration adapter. Lexical screening can miss paraphrases and overflag quotations, so independently labelled evaluation is needed. Redaction remains best effort; synthetic data is therefore recommended. At 10x peak throughput, text processing, pending-request scans, CPython CPU work, serialization and retention can become bottlenecks. Proposed improvements include a bounded durable queue partitioned by call ID, process workers, policy-versioned idempotent storage, a pending-request queue, telemetry histograms and backpressure. Daily average capacity does not establish burst capacity or live-call latency.

## 8. AI Assistance Audit Log

OpenAI Codex (GPT-6-based assistant and delegated coding/review agents) supported implementation and testing. Core audits run offline, and optional provider-configured review calls models only when requested. Initial AI redaction missed quoted passwords and digits embedded in identifiers. Reviewing these boundaries led to quote-aware and contiguous-digit masking, backed by regression tests. An unread-body Windows HTTP reset was also identified and fixed. Further details and remaining human checks are documented in docs/AI_AUDIT.md.
