# SignalDesk

**Problem 4 - AI Voice Agent Safety & Invariant Verification**

An offline safety auditor for closed-call transcripts and trusted, timestamped call events. It checks consent, identity, disclosures and human escalation, then attaches inspectable evidence to each finding. The responsive dashboard supports light and dark themes, a closable sidebar, borderless cards, keyboard-accessible filters and an interactive outcome donut. An optional three-agent AI review adds independent assessments, peer discussion and a final evidence-linked conclusion.

![SignalDesk dashboard showing call audit metrics, evidence activity, policy findings, and outcome breakdown](docs/images/signaldesk-dashboard.jpg)

*SignalDesk dashboard with the bundled synthetic call dataset.*

## Run end-to-end with one command

Prerequisite: Python 3.12 or 3.13. The rule auditor, demo and tests require no installation, API keys, network calls or third-party dependencies. Optional AI review connects to the provider and model you configure; a local provider can run without internet access.

```powershell
python run.py demo
```

This runs all 108 automated tests, audits 12 synthetic calls, and writes `output/report.json` and a portable `output/report.html`. A failure returns a nonzero exit code. AI provider calls are mocked in tests, so the demo remains offline. The deterministic demo completes locally within the assignment's three-minute sample-run limit; this does not measure AI inference or a cold container build.

## Open the dashboard

```powershell
python run.py serve
```

Open <http://127.0.0.1:8765>. Stop with Ctrl+C. If the port is occupied, use `python run.py serve --port 8766`.

- Browse the synthetic call queue; search by call or agent and filter by status.
- Select a call to inspect findings, redacted evidence and its event timeline.
- Import `data/demo.json` or `data/demo.jsonl`; export the resulting JSON report.
- Select an outcome donut segment or legend entry to filter the call queue.
- Open or close navigation and switch between light and dark themes; preferences persist in this browser.
- Inspect the policy and saved measured benchmark in the sidebar.
- Use Ctrl+K (Cmd+K on macOS) to focus call search. Icons are bundled locally; see [third-party notices](THIRD_PARTY_NOTICES.md).

The HTTP server binds to loopback and is a local demonstration server, not an internet deployment server. Uploaded source calls and results remain in browser memory until replaced or the page closes; the server processes uploads without saving them. Use synthetic inputs: display redaction is best effort.

## Optional three-agent review

Open **Settings**, choose your provider or a custom OpenAI-compatible endpoint, enter its endpoint and model, and provide an API key when required. The initial Custom provider form has no endpoint, model or key preconfigured. Connections support OpenAI-compatible services such as Groq, OpenRouter and Ollama, plus native Anthropic and Gemini APIs. Local Ollama can use loopback HTTP without a key; remote connections require HTTPS. Credentials and connection settings are kept only in the running server's memory. Keys are never returned by the API and are not written to disk or browser storage. Restarting the server removes the connection. Settings also provides a Remove API key action.

Select a call and choose **Run review**. Policy, conversation and evidence specialists first assess the call in parallel. All three then receive the initial assessments and discuss gaps or disagreements in a second parallel round. A final synthesis reconciles their assessments, preserves unresolved disagreements and cites event IDs. This makes seven model requests across three dependent stages (3 + 3 + 1). Concise output and parallel reviewer rounds reduce waiting; actual duration depends on the provider and model.

Only the server's sanitized call context is sent to the configured provider. Each review accepts one call, limits that context to 64 KiB, allows one active review per server, uses a 12-second provider request timeout and has a 36-second review deadline. Deterministic findings remain authoritative; AI cannot clear an existing rule violation or review requirement. Failed or timed-out reviews show an error and preserve the rule audit. Completed AI stages and conclusions are included under `ai_reviews` in the dashboard's exported JSON report. Live provider quality and latency have not been measured; automated tests use mocked providers.

## Other commands

```powershell
python run.py test
python run.py audit data/demo.jsonl --output output/imported
python run.py audit data/demo.json --policy policies/default.json
python run.py benchmark --calls 100000 --seed 42 --repeats 3
```

File and HTTP batches are limited to 2 MiB and 500 calls; each call is limited to 2,000 events and 4,000 characters per utterance. The benchmark uses a streaming synthetic generator, so its call count is independent of batch-file limits. See [the input contract](docs/INPUT.md).

## Architecture and execution flow

```text
JSON / JSONL / synthetic generator
        |
bounded input + strict schema validation
        |
deduplicate exact retries / reject conflicting event IDs
        |
sort by timestamp, then event ID
        |
policy state machine + normalized language review screen
        |
best-effort redaction + evidence-linked findings
        |
JSON envelope / portable HTML / local dashboard
```

| Module | Responsibility |
|---|---|
| `models.py` | Strict event/policy schemas, normalization, sanitization |
| `engine.py` | Deterministic event preconditions, deadlines, review findings |
| `samples.py` | Synthetic demo and seeded workload generator |
| `reporting.py` | Summary envelopes and escaped HTML reports |
| `io.py`, `server.py` | Bounded input and local HTTP boundary |
| `ai_review.py` | Session-only credentials, bounded parallel review rounds and validated synthesis |
| `benchmark.py` | Repeated measurements with environment/methodology |
| `web/` | Dependency-free, accessible dashboard |

Policies are data, not sample-answer lookup tables. Custom policies can change required disclosures, action prerequisites, deadlines and review phrases without changing the engine. Input facts are never interpreted as executable instructions.

## Guarantees under the declared input model

- Active consent is action-scope specific. A grant must be strictly earlier than an action; revocation or denial wins a timestamp tie, including against a simultaneous grant.
- Identity and required disclosures must strictly precede protected actions.
- Required disclosures are due within 15 seconds; handoff requests must be completed within 30 seconds and before call end. Boundary values are inclusive. These values are illustrative policy, not regulatory requirements.
- Input reordering cannot change a result. Exact event retransmissions are deduplicated; conflicting copies and unsupported fields fail closed.
- A call must contain exactly one terminal `call_end`. Incomplete streams are rejected rather than labelled safe.
- Structured invariant findings yield `violation`; language-only matches yield `review`; no findings yield `pass`, which is not safety certification.

See [architecture, limits and defense notes](docs/ARCHITECTURE.md). Tests cover invalid input, ordering, boundary times, revocation, duplicates, Unicode obfuscation, redaction, HTTP, CLI, and HTML escaping.

## Actual benchmark

Saved evidence: [`benchmarks/latest.json`](benchmarks/latest.json), measured December 6, 2026.

| Measurement | Result |
|---|---:|
| Calls per run / repeated runs | 100,000 / 3 |
| Median-throughput run duration | 74.492 s |
| Median run throughput | 1,342.43 calls/s |
| Per-call p50 / p95 / p99 | 0.524 / 0.938 / 1.266 ms |
| Throughput range across runs | 1,277.20-1,688.40 calls/s |
| Mean events per call | 10.831 |

Environment: Python 3.13.1, Windows 11, Intel64 Family 6 Model 140, 8 logical CPUs; sequential single-process execution. Seed 42, 100 warm-up calls; 12 synthetic scenario families with varied wording and timings. Throughput includes generation and result counting; per-call latency covers validation, checks and sanitized result construction. Both exclude HTTP, browser, disk/report serialization, audio/ASR and model inference. Repeated-run spread is descriptive, not a confidence interval. No real-world semantic precision/recall is claimed. The experiment audits 100,000 closed calls, not 100,000 simultaneous live calls.

## Reproducible container

The Dockerfile pins Python 3.12.16 using an immutable linux/amd64 image manifest digest. The Python dependency set is empty (`requirements.lock`); the UI has no external assets or packages.

```powershell
docker build --platform linux/amd64 -t signaldesk .
docker run --rm signaldesk demo
```

Single build-and-run command, when Docker is running:

```powershell
docker build --platform linux/amd64 -t signaldesk . && docker run --rm signaldesk demo
```

The pinned image builds successfully with Docker Engine 29.9.3. The container runs as a nonroot user and starts the dashboard by default; pass `demo` as shown above for finite offline execution. All 108 tests pass on local Python 3.13.1 and container Python 3.12.16; the container suite took 11.799 seconds. A mapped read-only container served health, the 12-call demo, initially unconfigured Settings and dashboard scripts successfully. Browser verification exercised both reviewer rounds, the final conclusion and exported `ai_reviews` against a local test provider; this does not measure a real AI model. Cold image-download timing and AI provider inference are excluded from the saved benchmark. Use the Python command above for the loopback dashboard, or `docker compose up --build` for the mapped container dashboard at <http://127.0.0.1:8766>.

## Submission status

This is a working prototype, not a submitted entry. [SUBMISSION.md](SUBMISSION.md) follows the required eight-section template and is below 800 words. [Readiness checklist](docs/READINESS.md) lists the remaining metadata, repository access, frozen-SHA and coordinator checks. [AI assistance log](docs/AI_AUDIT.md) records actual mistakes and fixes.

Scope assumptions need coordinator confirmation: transcript/event input is acceptable; the illustrative policy and synthetic data are a baseline. No audio transcription, live telephony, universal language understanding, signed upstream-event authentication or legal-compliance certification is implemented.
