# Challenge readiness

## Implemented and verified locally

- [x] Problem 4 prototype with modular `src/` and `tests/`.
- [x] README explains architecture and finite one-command demo.
- [x] No third-party runtime/test/UI dependencies; image digest pinned.
- [x] 108 automated unit, invariant, sample, CLI, HTTP, provider-adapter and report tests pass on local Python 3.13.1.
- [x] Pinned Python 3.12.16 image builds with Docker Engine 29.9.3; all 108 tests pass in the container in 11.799 seconds.
- [x] Mapped read-only restricted container serves health, 12-call demo, initially unconfigured custom-provider Settings and dashboard scripts successfully.
- [x] Sample demo finishes within the three-minute local execution limit.
- [x] Seeded 100,000-call benchmark repeated three times; raw results and assumptions saved.
- [x] Dashboard visually inspected at desktop and 375px mobile widths; search, filters, call selection, redacted evidence, timeline, policy and benchmark panels exercised. JSONL file import and report download verified in-browser.
- [x] Browser review flow tested with a local test provider: three independent reviewers, three peer-discussion responses, final conclusion and exported `ai_reviews`. This verifies integration, not live AI quality or latency.
- [x] Provider-neutral Settings starts with blank endpoint, model and key; keys remain in server memory. Sidebar controls, themes and custom dropdowns use neutral focus states.
- [x] Git remote configured for <https://github.com/dshambhavi980-cpu/AI-Voice-Agent-Safety-Invariant-Verification>.
- [x] Required eight-section SUBMISSION.md draft below 800 words.
- [x] Real AI mistakes, diagnoses and fixes recorded.

## Before submission

- [ ] Confirm the intended calendar date for “Sunday, 5 PM IST.” The PDF is undated; do not infer it is December 6, 2026 merely because that was the build date.
- [ ] Confirm transcript/event-based auditing and illustrative policy are acceptable; obtain any additional evaluation dataset/schema.
- [ ] Verify the candidate metadata already entered in SUBMISSION.md.
- [ ] Confirm repository push and public/reviewer accessibility at the configured GitHub URL. No coordinator submission has been sent.
- [ ] Record cold image-download/build timing in the evaluator environment if required; existing rule benchmarks and container test duration exclude that measurement.
- [ ] Test imported data from the actual evaluator and broaden independent adversarial/semantic evaluation if supplied. The 100,000-call generator is a throughput workload, not held-out accuracy proof.
- [ ] Rehearse the architectural defense, especially trusted upstream events, conservative tie handling, lexical limits and concurrency/backpressure limitations.
- [ ] Freeze the final commit and push before cutoff; send its exact SHA, name/roll, chosen title and repository URL to the assigned campus coordinator.
- [ ] Do not push post-deadline commits to the submitted branch.

## Commit-SHA field ambiguity

Changing a committed file to embed that same commit's SHA changes the commit. Ask the coordinator how they want the in-repository SUBMISSION.md field handled. Keep the final frozen SHA in the coordinator message; do not invent a hash. Until a convention and final freeze are established, the draft explicitly marks this metadata pending.

## Guideline template errors

Use **Problem 4 - AI Voice Agent Safety & Invariant Verification**, not the unrelated smart-order-router example. References to Problems 7/10 and double-fills are inconsistent template examples, not additional tasks. A graphical UI is conditional in the assignment; this prototype includes one anyway.
