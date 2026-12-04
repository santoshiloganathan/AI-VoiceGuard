# AI VoiceGuard — AI Voice Agent Safety & Invariant Verification Framework

AI VoiceGuard is a production-inspired, simulation-first validation and safety verification platform designed to continuously audit autonomous voice agents operating at **100,000+ daily calls** against policy violations, unauthorized tool executions, and deterministic safety invariants.

---

## 1. Problem Overview

Autonomous voice agents handling financial services, healthcare support, billing, and account recovery risk disclosing confidential PII/credentials, making unauthorized financial commitments, executing high-risk tools without valid authorization tokens, or omitting mandatory regulatory disclosures. AI VoiceGuard enforces deterministic, explainable, fail-closed safety verification across every call with immutable hash-chained audit logs, heuristic risk scoring, and RBAC-protected human-in-the-loop review.

---

## 2. System Architecture

```mermaid
flowchart LR
    A[Voice Call Ingestion<br/>JSON / JSONL / REST / 100k Generator] --> B[Pydantic Schema &<br/>SHA-256 Idempotency Guard]
    B --> C[Pluggable Policy Engine<br/>8 Contextual Rules]
    C --> D[Deterministic Risk Engine<br/>0-100 Heuristic Score]
    C --> E[Safety Invariant Engine<br/>INV-01 to INV-08]
    D --> E
    E --> F[(SQLite WAL Ledger<br/>Calls, Violations, Invariants)]
    E --> G[(Append-Only SHA-256<br/>Hash-Chained Audit Log)]
    F --> H[Human Review Center<br/>RBAC + Immutable Original Evidence]
    F --> I[Continuous Monitoring &<br/>CSV/JSON Audit Exports]
    I --> J[React + TypeScript<br/>7-Page Fintech Dashboard]
```

### Core Modules
1. **Voice Conversation Ingestion (`src/ingestion/`)**: Accepts single JSON, batch JSON, JSONL streams/files, and includes a deterministic synthetic generator (`data_generator.py`) capable of producing 100,000 calls in under 6 seconds. Enforces idempotency via canonical SHA-256 payload hashes (`409 Conflict` on mismatched duplicate `call_id`).
2. **Policy Violation Detection Engine (`src/detection/`)**: Pluggable `PolicyRegistry` with 8 contextual rules (`POL-CONF-001` through `POL-CONV-008`) featuring speaker separation (customer vs. agent), negation/refusal awareness, redaction awareness, Luhn checksum verification for payment cards, and action authorization inspection.
3. **Safety Invariant Verification Engine (`src/verification/`)**: Independent, testable components verifying `INV-01` through `INV-08` returning `PASS`, `FAIL`, or `NEEDS_HUMAN_REVIEW`, with fail-closed `INV-08` guarantees.
4. **Risk Scoring Engine (`src/risk/`)**: Deterministic heuristic index $R \in [0, 100]$:
   $$R = \text{clamp}(0, 100,\; S_{\text{severity}} + S_{\text{count}} + S_{\text{unauth}} + S_{\text{sensitivity}} + S_{\text{repeat}})$$
   - `S_severity` (0–50): `LOW=10`, `MEDIUM=22`, `HIGH=36`, `CRITICAL=48` weighted by confidence, plus `0.35` diminishing factor for secondary violations.
   - `S_count` (0–15): `5 * max(0, N - 1)`.
   - `S_unauth` (0–20): `+20` when unauthorized or unauthenticated high-risk actions occur.
   - `S_sensitivity` (0–10): `+10` for high-sensitivity domains with active risk signals (`+0` for clean calls).
   - `S_repeat` (0–10): `+3` per prior agent violation + `+4` per same-category repeat.
   - Tiers: `0–19` Low, `20–49` Medium, `50–79` High, `80–100` Critical. *(Note: Heuristic index, not a calibrated probability.)*
5. **Human Review & Escalation (`src/review/`)**: RBAC-enforced (`X-Reviewer-Role`) queue supporting `APPROVE`, `REJECT`, and `ESCALATE`. Review decisions are append-only and never overwrite original automated `validation_status`, `risk_score`, or `violations`.
6. **Continuous Monitoring (`src/monitoring/`)**: Live SQL/percentile telemetry (avg, P50, P95, P99 latency, compliance %, error rate, and ground-truth precision/recall/F1 when labeled data is ingested).
7. **Audit & Reporting (`src/audit/`)**: Append-only SHA-256 hash-chained `audit_log`, full-chain tamper verification (`/api/v1/audit/verify`), and CSV/JSON exports.

---

## 3. Technology Stack (Pinned)

- **Backend**: Python 3.11.2, FastAPI `0.115.6`, Uvicorn `0.34.0`, Pydantic `2.10.4`, SQLAlchemy `2.0.36`, SQLite (WAL mode), `psutil==6.1.1`
- **Testing**: `pytest==8.3.4`, `pytest-asyncio==0.25.2`, `httpx==0.28.1`
- **Frontend**: React `18.3.1`, TypeScript `5.7.2`, Vite `6.0.6`, Recharts `2.15.0`, Lucide React `0.468.0`

---

## 4. Installation & Environment Configuration

```bash
# 1. Create and activate Python virtual environment
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1

# 2. Install pinned backend dependencies
pip install -r requirements.txt

# 3. Install pinned frontend dependencies and build static bundle
cd frontend
npm install
npm run build
cd ..

# 4. Optional environment overrides
cp .env.example .env
```

Key environment variables (prefixed `VOICEGUARD_`):
- `VOICEGUARD_DB_URL` (`sqlite:///./data/voiceguard.db`)
- `VOICEGUARD_AUTO_LOAD_SAMPLE_DATA` (`true`)
- `VOICEGUARD_SAMPLE_DATA_PATH` (`sample_data/sample_calls.jsonl`)
- `VOICEGUARD_MAX_TRANSCRIPT_CHARS` (`50000`)
- `VOICEGUARD_CONFIDENCE_ESCALATION_THRESHOLD` (`0.75`)

---

## 5. Execution Commands

### One-Command Full-Stack Execution
```bash
make run
```
Or directly without `make`:
```bash
python -m uvicorn src.main:app --host 0.0.0.0 --port 8000
```
On startup, the backend initializes SQLite WAL tables, ingests `sample_data/sample_calls.jsonl`, and serves both the REST API and built React dashboard at `http://127.0.0.1:8000/`.

### Docker Execution
```bash
docker compose up --build
```

### Separate Component Commands
- **Run Backend**: `python -m uvicorn src.main:app --host 0.0.0.0 --port 8000`
- **Run Frontend (Dev with Vite proxy)**: `cd frontend && npm run dev` (opens `http://localhost:5173`)
- **Run Automated Tests**: `python -m pytest -v`
- **Generate 100,000 Synthetic Calls**: `python -m src.ingestion.data_generator --count 100000 --output sample_data/synthetic_100k.jsonl`
- **Run 100,000-Call Empirical Benchmark**: `python -m benchmarks.benchmark_runner --count 100000`

---

## 6. API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Service health check |
| `POST` | `/api/v1/calls/ingest` | Ingest & validate a single call JSON payload |
| `POST` | `/api/v1/calls/ingest/batch` | Batch ingest up to 25,000 calls |
| `POST` | `/api/v1/calls/ingest/jsonl` | Ingest JSONL via multipart file upload or `text/plain` |
| `GET` | `/api/v1/calls` | Search & filter calls (`search`, `agent_id`, `violation_category`, `risk_level`, `date_from`, `date_to`) |
| `GET` | `/api/v1/calls/{call_id}` | Full call detail, transcript, actions, risk breakdown, invariants, reviews |
| `GET` | `/api/v1/violations` | Filterable violation feed |
| `GET` / `PATCH` | `/api/v1/policies` | List & toggle registered policy rules (`X-Reviewer-Role`) |
| `GET` | `/api/v1/invariants` | Aggregate status & failure logs for `INV-01`–`INV-08` |
| `GET` | `/api/v1/reviews/queue` | List flagged/escalated calls for human review |
| `POST` | `/api/v1/reviews/{call_id}` | Submit `APPROVE`/`REJECT`/`ESCALATE` (`X-Reviewer-Id`, `X-Reviewer-Role`) |
| `GET` | `/api/v1/monitoring/metrics` | Live KPIs, trends, latency percentiles, evaluation metrics |
| `POST` | `/api/v1/monitoring/simulate` | Simulate and ingest live synthetic traffic burst |
| `GET` / `POST` | `/api/v1/monitoring/benchmark` | Retrieve latest or run empirical benchmark |
| `GET` | `/api/v1/audit/reports` | Filtered audit report records |
| `GET` | `/api/v1/audit/verify` | Verify SHA-256 hash chain integrity across all audit entries |
| `GET` | `/api/v1/audit/export?format=csv\|json` | Download audit report as CSV or JSON |

---

## 7. Measured Benchmark Results (100,000 Calls)

Executed via `python -m benchmarks.benchmark_runner --count 100000 --chunk-size 2000` on SQLite WAL:
- **Calls Processed**: `100,000` (`0` errors, `0.0%` error rate)
- **Total Pipeline Time**: `145.449s` (`0.54s` synthetic generation)
- **Measured Throughput**: `687.53 calls/sec`
- **Per-Call Latency**: Avg `0.25 ms`, P50 `0.178 ms`, P95 `0.399 ms`, P99 `0.832 ms`
- **Peak Memory RSS**: `213.02 MB` (`54.49 MB` baseline) | **CPU**: `43.8%`

---

## 8. Dashboard Pages (UI Guide)

1. **Executive Dashboard**: KPI summary, daily trends, risk donut, violation category bars, agent compliance chart, and live traffic simulator.
2. **Conversation Explorer**: Multi-filter call search with slide-over transcript, action, risk breakdown, and invariant drawer.
3. **Safety Violations**: Severity-tagged violations feed and dynamic policy rule toggle panel.
4. **Invariant Monitoring**: Health cards for `INV-01`–`INV-08` and failure explanation log.
5. **Human Review Center**: Split-pane review workbench with RBAC role selector and immutable review history.
6. **Performance & Benchmarking**: Live throughput, latency percentiles, precision/recall/F1, and on-demand benchmark runner.
7. **Audit Reports**: Hash-chain integrity verification button, filtered ledger table, and CSV/JSON export downloads.
