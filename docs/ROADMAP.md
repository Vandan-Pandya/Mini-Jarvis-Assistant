# Cypher (Mini JARVIS) — Development Roadmap

**Current Version:** `0.4.0`  
**Core Milestone Achieved:** End-to-end **text → single-call LLM plan → validation → confirmation gate → local execution → PostgreSQL audit log** works via both the interactive CLI and the FastAPI central server.

This roadmap tracks what is already built, known issues in the current code, and what remains to reach the full architecture described in `Report.txt`.

---

## 1. Completed Work

### Foundation & Configuration
- [x] Modular project layout (`central_server/`, `local_agent/`, `voice_client/`, `docs/`).
- [x] Environment-driven configuration via `.env` and `.env.example` (`central_server/config.py`).
- [x] Startup fail-fast check if `CYPHER_PASSCODE` (`central_server/config.py`) or `DATABASE_URL` (`central_server/database/connection.py`) is missing.
- [x] Pinned core dependencies in `requirements.txt` (FastAPI, Uvicorn, SQLAlchemy 2.0, psycopg v3, Pydantic v2, python-dotenv, Ollama).

### Database & Capability Registry
- [x] PostgreSQL connection setup with `pool_pre_ping=True` (`central_server/database/connection.py`).
- [x] Normalized 6-table SQLAlchemy schema (`central_server/database/models.py`): `messages`, `categories`, `scripts`, `parameters`, `permissions`, `execution_logs`.
- [x] Removed unused `devices` table and unused `Script.module_path` / `Script.function_name` columns from ORM models and PostgreSQL.
- [x] Single source of truth for tasks: `local_agent/tasks.py` (`TASK_REGISTRY` + `ParameterSpec`) drives both runtime execution and DB seeding.
- [x] Foreign-key integrity rules (`RESTRICT` for audit history, `CASCADE` for parameter/permission ownership, `SET NULL` for message deletion).
- [x] Standalone table creation script (`central_server/database/init_db.py`).
- [x] Idempotent capability seeder (`central_server/database/seed_scripts.py`) driven by `TASK_REGISTRY` that preserves manual `Script.is_enabled`, `Permission.is_allowed`, and `Permission.requires_confirmation` settings on re-run (use `--reset-permissions` to restore defaults).
- [x] Scoped, parameterized DB access layer (`central_server/database/registry_service.py`) designed as the future MCP boundary.

### Security & Central Server API
- [x] Single-owner constant-time passcode verification (`central_server/services/owner_auth.py` using `hmac.compare_digest`).
- [x] Header-based API authentication (`X-Cypher-Passcode` via `verify_owner` in `central_server/api/dependencies.py`).
- [x] Health check (`GET /`) and passcode check (`POST /verify`) endpoints (`central_server/main.py`).
- [x] Protected prompt storage routes: `POST /messages/` and `GET /messages/` (`central_server/api/messages.py`).
- [x] Protected agent routes: `GET /agent/capabilities`, `GET /agent/logs`, `POST /agent/plan`, `POST /agent/execute` (`central_server/api/agent.py`).
- [x] Strict Pydantic v2 request/response schemas (`central_server/api/schemas.py`), including mutually-inclusive validation requiring `prompt` or `plan`.
- [x] Migration away from older multi-conversation API (`conversation.py`) to streamlined single-owner `messages.py` (currently in working tree).

### Local Planning, Validation & Execution
- [x] Single-call structured JSON planner (`local_agent/planner.py`) powered by local Ollama (`qwen3:1.7b`, `think=False`, `temperature=0.0`).
- [x] Live Desktop & `Projects` folder snapshot injected into planner prompt for accurate path grounding.
- [x] Capability loading from PostgreSQL with safe fallback to `TASK_REGISTRY`.
- [x] Pre-execution all-or-nothing plan validation (`local_agent/executor.py`): checks `script_id`, DB `is_enabled`/`is_allowed`, unexpected keys, and missing required parameters.
- [x] Dual-mode confirmation gate: interactive terminal `[y/N]` prompt and non-interactive API `confirmation_required` / `confirm=true` handshake.
- [x] Sequential execution with fail-closed behavior (remaining steps skipped after failure/denial).
- [x] Per-step timing (`duration_ms`) and fault-tolerant logging to `execution_logs` (`success`, `failed`, `denied`, `skipped`).
- [x] Stage-level and end-to-end latency metrics (`db_retrieval_ms`, `prompt_build_ms`, `llm_ms`, `planning_total_ms`, `validation_ms`, `execution_ms`, `total_ms`) captured across planner, executor, API (`timings_ms`), CLI report, and `execution_logs.timings`.
- [x] Safe local task handlers (`local_agent/tasks.py`): `open_folder`, `list_folders`, `create_folder`, `open_url` with Desktop path-traversal protection and HTTP/HTTPS scheme validation.
- [x] Interactive CLI runner with 3-attempt passcode lock and structured completion report (`local_agent/run_agent.py`).
- [x] Initial non-executing prototype (`local_agent/open_folder_agent.py`).

### Documentation
- [x] Architecture & requirements specification (`Report.txt`).
- [x] Project structure & Mermaid workflow guide (`docs/PROJECT_STRUCTURE_AND_WORKFLOW.md`).
- [x] Technical architecture walkthrough for engineers (`docs/TECHNICAL_ARCHITECTURE_GUIDE.md`).
- [x] Roadmap & status tracker (`docs/ROADMAP.md`).

---

## 2. Known Gaps & Minor Issues in Current Code

These are small, concrete observations verified directly in the current codebase:

- [x] **Validation-failure `skipped` list mismatch (fixed in `local_agent/executor.py`):** `execute_plan()` now validates every step before rejecting a plan so all invalid steps are recorded as `failed` and all valid steps are consistently returned and logged as `skipped` with a reason.
- [x] **Unwired `devices` table (removed):** Deleted from `models.py` and dropped from PostgreSQL until multi-device auth is needed.
- [x] **Duplicate task definitions (resolved):** Metadata now lives solely in `local_agent/tasks.py` (`TASK_REGISTRY` + `ParameterSpec`), and `seed_scripts.py` syncs directly from it.
- [x] **Unused registry columns (removed):** `Script.module_path` and `Script.function_name` were dropped from PostgreSQL, `models.py`, and `seed_scripts.py`; `TASK_REGISTRY` is now the single source of truth for runtime handlers and metadata.
- [x] **Re-seeding overwrites `Permission` fields (fixed in `central_server/database/seed_scripts.py`):** Normal re-seeds now preserve existing `Permission.is_allowed` and `Permission.requires_confirmation` values (matching `Script.is_enabled`); pass `--reset-permissions` to restore `TASK_REGISTRY` defaults.
- [x] **No type/default enforcement in `validate_step()` (fixed in `local_agent/executor.py`):** `validate_step()` now strictly checks declared `ParameterSpec.data_type` values (excluding `bool` from `int`/`float`) and applies typed `default_value` entries when optional parameters are omitted or `None`.
- [x] **Missing stage-level latency metrics (fixed):** Stage timings and end-to-end `total_ms` (excluding interactive confirmation wait time) are now returned by `/agent/execute`, printed in the CLI report, logged, and persisted in `execution_logs.timings`. Per-step `duration_ms` is preserved.
- [x] **Two-phase confirmation re-runs earlier steps (fixed via `remaining_plan`):** When `/agent/execute` pauses with `confirmation_required=True`, it now returns `remaining_plan` containing only the unexecuted steps starting at the confirmation step, so resending `{plan: remaining_plan, message_id, confirm: true}` resumes without re-running completed steps.
- [x] **Uncommitted refactor in working tree (committed):** The `conversation.py` → `messages.py` refactor, `TASK_REGISTRY` unification, column/table cleanup, validation/timing/confirmation improvements, and updated docs are committed to `main`.

---

## 3. Remaining Work (Planned Phases)

### Phase 1 — Reliability, Testing & Code Hygiene (High Priority)
- [x] Update `README.md` with quickstart, API table, registered tasks, and links to `docs/`.
- [x] Commit/finalize the `messages.py` refactor and schema cleanup in git.
- [x] Fix validation-failure handling in `executor.py` (validate all steps, report every error, and match `skipped` payload with DB logs).
- [x] Preserve existing DB `Permission` policy fields (`is_allowed`, `requires_confirmation`) on re-seed, with `--reset-permissions` flag to restore defaults.
- [ ] Add automated unit & integration tests (`tests/`) covering:
  - `resolve_desktop_path()` / `find_desktop_folder()` traversal & edge cases
  - `open_url()` scheme blocking
  - `validate_step()` unknown script, disabled/disallowed policy, extra/missing params
  - `execute_plan()` interactive & non-interactive confirmation, failure skip propagation
  - FastAPI endpoints (`/verify`, `/messages`, `/agent/*`) including `401` auth checks
  - `owner_auth.verify_passcode()` constant-time check
- [x] Eliminate duplicate task definitions by generating seed records directly from `TASK_REGISTRY`.
- [ ] Add Alembic database migrations to replace manual `create_all()` for schema changes.
- [x] Add parameter type validation and default value application from `ParameterSpec` (`TASK_REGISTRY`).
- [x] Instrument pipeline stage timings (DB fetch, prompt construction, LLM call, validation, execution, total response time) as specified in `Report.txt`.

### Phase 2 — Multi-Action Planning & Execution Engine
- [ ] Extend `PlanStep` schema with:
  - `depends_on: list[int]` (explicit step dependencies)
  - output keys / references (pass output from step A into parameter of step B)
- [ ] Support safe parallel execution for independent steps (e.g., `ThreadPoolExecutor` / `asyncio` for I/O-bound tasks) while preserving dependency ordering.
- [x] Fix resume behavior for two-phase confirmation (return `remaining_plan` so already-completed steps aren't re-run).
- [ ] Add optional single-retry / LLM replanning hook for unexpected runtime failures (kept strictly off the happy path).

### Phase 3 — MCP Server Boundary
- [ ] Build an MCP server (under `central_server/agent/` or a dedicated module) wrapping `registry_service.py`.
- [ ] Expose only narrowly scoped operations: list capabilities, get script details, get parameters, check enabled/permission status, write/read execution logs.
- [ ] Configure a restricted, least-privilege PostgreSQL user for the MCP server.
- [ ] Add relevant-capability filtering (category/keyword/embedding retrieval) so only relevant scripts are sent to the LLM as the registry grows.

### Phase 4 — Cloud LLM Provider Abstraction
- [ ] Create a clean planner provider interface so the LLM backend can be swapped without touching `executor.py` or API routes.
- [ ] Implement providers for:
  - Local Ollama (current: `qwen3:1.7b`)
  - Groq (low-latency cloud inference candidate)
  - Google Gemini (strong multi-step reasoning candidate)
- [ ] Benchmark latency, JSON schema compliance, and multi-action accuracy across candidates and finalize default provider/model.
- [ ] Generalize `_get_desktop_snapshot()` so environment context is modular and bounded (avoid bloating prompts when Desktop has many folders).

### Phase 5 — Voice Client (`voice_client/`)
- [ ] Evaluate and integrate **Faster-Whisper** for local Windows speech-to-text (model size vs latency benchmark).
- [ ] Add microphone capture, push-to-talk / VAD (and optional wake word).
- [ ] Connect transcribed text to `POST /agent/execute` (or local agent client) with owner verification.
- [ ] Add text-to-speech (TTS) responses for completion summaries and voice-friendly confirmation prompts.

### Phase 6 — Capability Expansion & Multi-Device Hardening
- [ ] Add new safe task modules across categories from `Report.txt`:
  - **Applications:** launch apps, open project folder in VS Code, run app scripts
  - **File Management:** search files, create/read/write text files safely, move/rename (with confirmation)
  - **Browser:** search queries, extract/save useful links
  - **System Controls:** volume, brightness, lock/sleep, screenshot (with appropriate confirmation/risk levels)
  - **Productivity:** notes, reminders, timers
- [ ] Re-introduce a `devices` table when per-device token authentication is needed (hashed tokens, revoke/deactivate devices, update `last_seen_at`).
- [ ] Add production/network hardening if accessed beyond localhost: CORS policy, rate limiting on `/verify`, TLS/reverse-proxy guidance, and structured logging.
- [ ] Decide fate of `local_agent/open_folder_agent.py` (archive or remove once superseded by tests/examples).

---

## 4. Decision Tracker (Aligned with `Report.txt`)

| Topic | Status | Current / Agreed Direction |
|---|---|---|
| Local Python execution agent | Agreed & Built | Separate planner from local allowlisted executor |
| Database | Agreed & Built | PostgreSQL with SQLAlchemy 2.0 & `psycopg` v3 |
| Code vs metadata separation | Agreed & Built | Executable Python stays in modules; DB stores metadata/policy/logs |
| Single initial LLM call | Agreed & Built | Full multi-step JSON plan returned in one call |
| Plan validation before execution | Agreed & Built | Full-plan pre-validation + fail-closed execution |
| Main LLM provider & model | Pending | Currently using Ollama `qwen3:1.7b` locally; Groq vs Gemini benchmark pending |
| STT engine & model size | Pending | Faster-Whisper is preferred Windows candidate; not yet implemented |
| MCP server implementation | Pending | `registry_service.py` ready to wrap; MCP server not yet built |
| Final `ExecutionPlan` schema | Pending | Basic `steps` works; `depends_on` & output references still needed |
| Parallel execution & replanning rules | Pending | Currently sequential with no automatic replanning |

---

## 5. Suggested Next Milestone (`v0.5.0`)

1. Commit the `messages.py` refactor and fix the `skipped` slice bug in `executor.py`.
2. Add a `tests/` suite covering `tasks.py`, `executor.py`, `owner_auth.py`, and FastAPI routes.
3. Add pipeline stage timing metrics and `remaining_plan` support for confirmation resumes.
4. Benchmark `qwen3:1.7b` vs Groq vs Gemini behind a small pluggable planner interface.
5. Add 3–4 high-value tasks (e.g., `open_in_vscode`, `search_web`, `create_file`, `find_file`) with updated registry seeding.
