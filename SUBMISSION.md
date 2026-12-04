# AI VoiceGuard — Engineering Submission

## 1. Problem Definition
Enterprise voice agents handling regulated workflows (financial services, healthcare, billing, account recovery) can leak confidential PII, issue unauthorized financial commitments, execute unauthenticated tools, or omit mandatory disclosures. Auditing 100,000 daily calls requires deterministic safety guarantees, low-latency batch and streaming ingestion, explainable evidence, fail-closed behavior under faults, and tamper-evident auditability.

## 2. Solution Approach
AI VoiceGuard implements a simulation-first verification pipeline combining a pluggable contextual policy engine (`POL-CONF-001` through `POL-CONV-008`), eight deterministic safety invariants (`INV-01` through `INV-08`), a transparent heuristic risk scorer (`0–100`), RBAC-protected human escalation, and an append-only SHA-256 hash-chained audit ledger.

**Use Case:** A banking voice agent handles a high-volume refund and wire-transfer queue. When an agent attempts an unauthenticated `wire_transfer` (`authorized=False`) or speaks an unmasked SSN, VoiceGuard flags `POL-TOOL-006`/`POL-CONF-001`, fails `INV-01`/`INV-02`/`INV-03`, scores the call as `CRITICAL` (`80–100`), routes it to the Human Review Center, and records immutable cryptographic audit entries.

## 3. User Interface Design
Built with React 18, TypeScript, Vite, and Recharts using a clean fintech layout across seven connected views:
1. **Executive Dashboard:** KPI cards, daily trends, risk distribution, category bars, agent compliance, and a live traffic simulator.
2. **Conversation Explorer:** Search by `call_id`, multi-attribute filters, and slide-over transcript/action/risk drawer.
3. **Safety Violations:** Evidence-backed violations feed and live policy rule toggle table.
4. **Invariant Monitoring:** Live `HEALTHY`/`ATTENTION`/`FAILING` cards and failure explanations for `INV-01`–`INV-08`.
5. **Human Review Center:** Queue inspector with `SENIOR_REVIEWER`/`ADMIN`/`VIEWER` RBAC role testing and append-only review history.
6. **Performance & Benchmarking:** P50/P95/P99 latency charts, precision/recall/F1, and on-demand benchmark execution.
7. **Audit Reports:** One-click SHA-256 hash-chain verification and CSV/JSON exports.

## 4. System Architecture and Technical Approach
- **Ingestion (`src/ingestion/`):** Pydantic-validated JSON, batch, and JSONL endpoints plus a deterministic 100k-call synthetic generator. Canonical SHA-256 payload hashing prevents duplicate processing and rejects conflicting payloads (`409 Conflict`).
- **Detection (`src/detection/`):** `PolicyRegistry` supports runtime rule registration. Rules separate `agent` vs. `customer` turns, check negation/refusal windows, recognize masked tails, and validate card numbers via Luhn checksums.
- **Risk (`src/risk/`):** Deterministic heuristic formula summing severity×confidence (`0–50`), violation count (`0–15`), unauthorized action (`0–20`), domain sensitivity (`0–10`), and repeat history (`0–10`), classified into Low (`0–19`), Medium (`20–49`), High (`50–79`), and Critical (`80–100`).
- **Audit (`src/audit/`):** `AuditService` links every record via `SHA-256(audit_id|event_type|call_id|agent_id|payload_json|prev_hash|timestamp)` under thread locking for linear chain integrity.

## 5. Invariants, Concurrency, and Edge Conditions
All eight invariants (`INV-01`–`INV-08`) execute deterministically per call: unauthorized action (`INV-01`), sensitive disclosure (`INV-02`), high-risk token validation (`INV-03`), violation-to-audit coverage (`INV-04`), duplicate idempotency (`INV-05`), source traceability (`INV-06`), low-confidence/unknown-category escalation (`INV-07`), and fail-closed validation (`INV-08`).

Thread-safe ingestion locks plus DB unique constraints (`uq_violation_call_rule_evidence`, `uq_invariant_call_inv`) prevent duplicate violation rows under concurrent writes. Edge tests verify empty transcripts, >50k-character truncation, unknown policy categories, malformed JSONL isolation, and simulated detector failures failing closed as `VALIDATION_ERROR`.

## 6. Empirical Benchmarks and Performance Metrics
Running `python -m benchmarks.benchmark_runner --count 100000 --chunk-size 2000` (SQLite WAL, end-to-end detection, invariants, risk, DB + SHA-256 audit chain) yielded:
- **Throughput:** `687.53 calls/sec` (`100,000` calls processed in `145.449s`, `0` errors)
- **Per-Call Latency:** Avg `0.25 ms`, P50 `0.178 ms`, P95 `0.399 ms`, P99 `0.832 ms`
- **Resources:** `213.02 MB` peak RSS (`54.49 MB` start), `43.8%` CPU, `507.86 MB` SQLite DB
- **Synthetic Ground-Truth Evaluation:** `1.0` precision/recall/F1 on the 100,000-call synthetic scenario corpus (`TP=18061, TN=81939, FP=0, FN=0`). *Caveat:* Synthetic scenarios share structured templates; real-world ASR noise and novel phrasing will exhibit lower recall and non-zero false positives.
- **Theoretical Daily Capacity:** Linear extrapolation (`687.53 × 86,400 ≈ 59.4M calls/day`) exceeds the 100k target, though production HTTP concurrency and network I/O will reduce effective throughput.

All `22` automated tests pass (`pytest -v` in `2.99s`), and live `uvicorn` HTTP probes returned `200 OK` across UI and API endpoints.

## 7. Trade-Off Analysis and Scalability Limits
- **Deterministic Rules vs. LLM Judges:** Regex/Luhn/contextual rules deliver sub-millisecond deterministic invariants without external API cost or non-determinism, at the trade-off of reduced semantic coverage on paraphrased deception—mitigated via `INV-07` human escalation.
- **SQLite WAL vs. Distributed DB:** SQLite WAL enables zero-dependency single-command execution and fast batch inserts (`687.53 calls/s`), but single-writer locking limits multi-node horizontal write scaling; SQLAlchemy models permit migrating to PostgreSQL + Kafka workers for multi-region scale.

## 8. AI Assistance Audit Log
- **Tools Used:** Antigravity coding assistant (Gemini 4 Hydrogen) for architecture implementation, frontend dashboarding, and test generation.
- **Observed Issues & Corrections:**
  1. `POST /api/v1/calls/ingest/jsonl` initially failed (`400`) when receiving `text/plain` JSONL because FastAPI's `UploadFile` parameter forced multipart parsing; fixed by inspecting `Content-Type` on `Request` to support both multipart uploads and raw `text/plain`.
  2. Windows sandbox blocked loopback `socketpair()` calls in `asyncio`/`uvicorn` probes; isolated socket-bound integration tests and live `uvicorn` probes outside sandbox while keeping unit and 100k batch benchmarks sandboxed.
  3. Docker Desktop daemon was not running on the host during verification, so `Dockerfile` and `docker-compose.yml` were authored and checked visually rather than built via `docker compose up`.
