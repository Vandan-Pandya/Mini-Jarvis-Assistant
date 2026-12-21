# Cypher (Mini JARVIS) — Technical Architecture Walkthrough

This guide breaks down every part of Cypher (`v0.4.0`) in plain engineering terms so you can walk another developer through **what each component does, why it is designed that way, and how the pieces fit together**.

---

## 1. Elevator Pitch & Core Principle

Cypher is a **personal desktop AI agent** written in Python for Windows. Instead of acting like a plain chatbot or letting an LLM generate and execute shell commands, Cypher separates **planning** from **execution**:

> **The LLM decides *what* should happen (structured JSON).**  
> **The local Python agent decides *whether* it is allowed and *how* to safely execute it.**

Key properties of the current build:
- **Single-call planning:** One LLM call converts a natural-language command into a full structured `ExecutionPlan`.
- **Zero arbitrary code execution:** Only pre-written functions registered in `local_agent/tasks.py` can ever run.
- **Database as metadata registry, not code store:** PostgreSQL tracks capabilities, parameters, permissions, prompts, and audit logs — never executable Python.
- **Graceful DB degradation:** If PostgreSQL is temporarily unreachable, the planner and executor fall back to in-memory `TASK_REGISTRY` metadata and log a warning rather than crashing.
- **Dual entrypoints:** Both an interactive CLI (`run_agent.py`) and a FastAPI HTTP server (`central_server/main.py`) reuse the exact same auth, planner, executor, and database helpers.

---

## 2. Walkthrough of Each Application Layer

### Layer 1: Configuration & Single-Owner Auth
Files: `central_server/config.py`, `central_server/services/owner_auth.py`, `central_server/api/dependencies.py`

- **Fail-fast config:** `config.py` calls `load_dotenv()` and raises `ValueError` at import time if `CYPHER_PASSCODE` is empty, preventing the server or CLI from running unsecured.
- **Constant-time comparison:** `verify_passcode()` uses `hmac.compare_digest(passcode.strip(), CYPHER_PASSCODE)` to avoid timing side-channel leaks.
- **Shared auth helper:** The same `verify_passcode()` function protects both:
  - the CLI (`getpass.getpass()`, 3-attempt lockout in `run_agent.py`), and
  - the FastAPI routes (via the `X-Cypher-Passcode` header dependency `verify_owner` in `dependencies.py`).
- **`POST /verify`:** Lets a client check the owner passcode up front and display a personalized welcome message using `OWNER_NAME`.

**Why this matters:** Right now Cypher is explicitly a **single-owner personal assistant**, so a shared passcode avoids over-engineering full user/account tables and JWT sessions before the core agent matures.

---

### Layer 2: Central Server API (FastAPI)
Files: `central_server/main.py`, `central_server/api/agent.py`, `central_server/api/messages.py`, `central_server/api/schemas.py`

- `main.py` initializes FastAPI (`version="0.4.0"`), exposes an unauthenticated health endpoint (`GET /`) and `POST /verify`, and mounts two router groups guarded at the router level by `dependencies=[Depends(verify_owner)]`:
  - **`/messages`** (`messages.py`): Persists incoming prompts (`POST /messages/`) and lists prompt history (`GET /messages/`).
  - **`/agent`** (`agent.py`):
    - `GET /agent/capabilities` — inspects what PostgreSQL currently allows the LLM to see.
    - `GET /agent/logs` — retrieves recent audit logs.
    - `POST /agent/plan` — dry-run endpoint that calls the LLM planner and returns JSON without executing anything.
    - `POST /agent/execute` — full pipeline endpoint: stores the prompt (or links an existing `message_id`), plans if no pre-built `plan` is supplied, validates and executes via `execute_plan(..., interactive=False)`, and returns a detailed completion report.
- `schemas.py` enforces strict Pydantic v2 validation: length limits on prompts/passcodes, bounded query limits, and a `@model_validator` on `AgentExecuteRequest` ensuring callers provide at least one of `prompt` or `plan`.
- **Two-phase confirmation over HTTP:** Because an HTTP server cannot prompt `input()` on stdin, `execute_task()` passes `interactive=False` and `confirm_destructive=not data.confirm`. If a step requires confirmation, the server returns `200 OK` with `confirmation_required: true`, the full `plan`, and `remaining_plan` (containing only unexecuted steps starting at the confirmation step). The UI asks the owner and sends `{plan: remaining_plan, message_id, confirm: true}` so earlier completed steps are never re-run.

---

### Layer 3: PostgreSQL Layer & Capability Registry
Files: `central_server/database/connection.py`, `models.py`, `registry_service.py`, `init_db.py`, `seed_scripts.py`

- **Connection setup (`connection.py`):** Uses SQLAlchemy 2.0 with `psycopg` v3 and `pool_pre_ping=True` so idle/stale DB connections recover automatically.
- **Data model (`models.py` — 6 tables):**
  - `messages`: Raw user prompts/requests.
  - `categories`: Logical capability groups (`File Management`, `Browser`).
  - `scripts`: Metadata for registered tasks (`id`, `script_name`, `description`, `category_id`, `is_enabled`).
  - `parameters`: Argument definitions (`data_type`, `is_required`, `default_value`) with a unique constraint on `(script_id, parameter_name)`.
  - `permissions`: 1-to-1 policy per script (`is_allowed`, `requires_confirmation`, `risk_level`, `notes`).
  - `execution_logs`: Complete audit trail (`script_id` [nullable for planner/empty-plan failures], `message_id`, `parameters` JSON, `execution_status`, `summary`, `result`, `error_message`, `duration_ms` [per-step], `timings` JSON [stage + end-to-end], `executed_at`).
- **Foreign-key intent:** Deleting a category or script referenced by logs is blocked (`ondelete="RESTRICT"`), deleting a script cascades to its own `parameters` and `permissions` (`CASCADE`), and deleting a message preserves its audit log (`SET NULL`).
- **Idempotent seeding (`seed_scripts.py`):** Reads directly from `local_agent.tasks.TASK_REGISTRY` (single source of truth) and is safe to re-run repeatedly. Updates metadata and parameters in place, while intentionally **preserving** existing `Script.is_enabled`, `Permission.is_allowed`, and `Permission.requires_confirmation` values (pass `--reset-permissions` to restore `TASK_REGISTRY` defaults).
- **Scoped access layer (`registry_service.py`):** Centralizes all parameterized SQLAlchemy queries (`get_enabled_capabilities`, `get_script_policy`, `save_message`, `get_messages`, `log_execution`, `get_recent_executions`). This module is specifically designed to be wrapped by an **MCP server** later without changing callers.

---

### Layer 4: LLM Planner
File: `local_agent/planner.py`

- **Current model:** Runs locally via Ollama using **`qwen3:1.7b`** (with `think=False`, `temperature=0.0`, `num_ctx=4096`).
- **Dynamic prompt assembly:**
  1. Loads enabled & permitted capability summaries from PostgreSQL via `get_enabled_capabilities()` (falling back to `TASK_REGISTRY` if DB is down).
  2. Takes a live snapshot of top-level folder names in `Desktop` and `Desktop/Projects` via `_get_desktop_snapshot()`. This grounds the small 1.7B model in real folder names so it doesn't hallucinate paths.
  3. Instructs the model to pick *only* registered `script_id`s or return `steps=[]` with `cannot_handle_reason`.
- **Structured output guarantee:** Passes `format=ExecutionPlan.model_json_schema()` directly to Ollama and validates the response with `ExecutionPlan.model_validate_json()`.

**Important note for technical discussions:** The original architecture spec (`Report.txt`) targets a cloud LLM (Groq or Gemini). The current codebase intentionally starts with a fast local `qwen3:1.7b` model via Ollama to validate the full planning/validation/execution pipeline at zero API cost.

---

### Layer 5: Validation & Execution Engine
File: `local_agent/executor.py`

The executor treats the LLM output as **untrusted input** and runs four distinct stages:

1. **Empty-plan guard:** If `plan.steps` is empty, logs a `failed` row with `cannot_handle_reason` and returns `overall_success=False`.
2. **All-or-nothing pre-validation:** Every step is validated *before* the first side effect runs:
   - `script_id` must exist in `TASK_REGISTRY`.
   - If PostgreSQL is reachable, checks `is_enabled` and `is_allowed`, and overlays DB's `requires_confirmation` flag onto the in-memory default.
   - Rejects unexpected parameter keys (`set(params) - set(spec.parameters)`).
   - Rejects missing or blank required parameters.
3. **Confirmation gate:** When `requires_confirmation` and `confirm_destructive` are both true:
   - CLI mode (`interactive=True`): Prompts `[y/N]` in the terminal.
   - API mode (`interactive=False`): Stops before execution, logs `denied`, skips remaining steps, and returns `confirmation_required=True`.
4. **Sequential execution & audit logging:**
   - Calls `spec.handler(**params)` and times it with `time.perf_counter()` (`duration_ms`).
   - Writes an `execution_logs` entry for every outcome (`success`, `failed`, `denied`, `skipped`) via `_record_log_safe()`.
   - Fails closed: if step *k* fails or is denied, steps *k+1…n* are immediately marked `skipped` rather than blindly continuing.

---

### Layer 6: Safe Local Task Handlers
Files: `local_agent/tasks.py`, `local_agent/open_folder_agent.py`

Each task is described by a frozen `TaskSpec` dataclass and stored in `TASK_REGISTRY`:

| `script_id` | Category | Confirmation? | Risk | What it does |
|---|---|---|---|---|
| `open_folder` | File Management | No | Low | Resolves folder (exact, case-insensitive, or 1-level subfolder under Desktop) and opens it in Windows Explorer (`os.startfile`) |
| `list_folders` | File Management | No | Low | Lists subdirectories in Desktop root or a given Desktop subfolder |
| `create_folder` | File Management | Yes | Medium | Creates a new relative folder path inside Desktop |
| `open_url` | Browser | No | Low | Opens an `http://` or `https://` URL in the default browser |

Built-in sandboxing helpers:
- `get_desktop_dir()` automatically prefers `~/OneDrive/Desktop` over `~/Desktop`.
- `resolve_desktop_path()` rejects empty/absolute paths and calls `target.is_relative_to(desktop)` to block `../` directory traversal.
- `find_desktop_folder()` handles casing differences and fails loudly if multiple folders share the same name.
- `open_url()` restricts URLs to `http://` and `https://` schemes (preventing `file://`, `javascript:`, or custom protocol launches).

`local_agent/open_folder_agent.py` is an **earlier standalone prototype** that matches a folder inside `Desktop/Projects` using Qwen 1.7B and only *prints* suggested PowerShell commands without executing anything. It is not imported by the main server or `run_agent.py`.

---

## 3. Concrete Example Trace

Suppose the user sends:  
> `"List my Desktop folders and create a folder called Demo"`

1. **Auth & Storage:** `verify_owner` checks `X-Cypher-Passcode`. FastAPI saves the prompt in `messages` → `message_id = 12`.
2. **Planning:** `planner.py` fetches the 4 enabled capabilities from PostgreSQL + current Desktop folder names, sends a single request to `qwen3:1.7b`, and receives:
   ```json
   {
     "steps": [
       {"step_id": 1, "script_id": "list_folders", "parameters": {"parent_folder": ""}},
       {"step_id": 2, "script_id": "create_folder", "parameters": {"folder_name": "Demo"}}
     ],
     "cannot_handle_reason": ""
   }
   ```
3. **Validation:** `executor.py` checks both steps against `TASK_REGISTRY` and DB `permissions`. Step 1 has `requires_confirmation=False`; step 2 has `requires_confirmation=True` (from PostgreSQL). Both pass parameter validation.
4. **Execution (API mode, `confirm=false`):**
   - Step 1 runs `list_folders("")` → succeeds in e.g. `2ms`, logged as `success`.
   - Step 2 hits the confirmation gate → logged as `denied`, returns `confirmation_required: true`, the full `plan`, `remaining_plan` (containing only step 2), and `message_id`.
5. **Owner Confirms (`confirm=true`):** The client sends `{plan: remaining_plan, message_id: 12, confirm: true}` to `POST /agent/execute`. Only step 2 executes and logs `success` — step 1 is not re-run.

---

## 4. Security Summary

| Threat | Current Mitigation |
|---|---|
| Arbitrary code / shell execution by LLM | Strictly blocked; executor runs only callables registered in `TASK_REGISTRY` |
| Hallucinated or disabled scripts | Rejected during pre-validation against both `TASK_REGISTRY` and PostgreSQL `is_enabled`/`is_allowed` |
| Unexpected / injected arguments | `unknown_keys = set(params) - set(spec.parameters)` causes full-plan rejection |
| Path traversal (`../../Windows`) | `resolve_desktop_path()` enforces relative paths and `target.is_relative_to(desktop)` |
| Dangerous URL schemes (`file://`, `cmd://`) | `open_url()` allows only `http://` and `https://` |
| Unintended destructive changes | `requires_confirmation` enforced in both CLI (`[y/N]`) and API (`confirm=true`) |
| Unauthorized local API / CLI access | Constant-time `hmac.compare_digest` passcode check + startup fail-fast if missing |
| LLM accessing database directly | LLM receives only summarized capability text; DB queries live strictly in `registry_service.py` |
| Partial side effects from bad plan | Entire plan is validated before step 1 runs; runtime failure skips all remaining steps |

---

## 5. Key Trade-offs & Design Decisions

| Decision | Benefit | Current Limitation |
|---|---|---|
| Hardcoded `TASK_REGISTRY` instead of dynamic `importlib` from DB columns | Prevents DB tampering from importing arbitrary modules | Requires a Python code edit + re-seed to register a brand-new handler |
| Local `qwen3:1.7b` (Ollama) today | Free, private, offline, fast iteration | Weaker reasoning on complex multi-step requests than cloud LLMs (Groq/Gemini) |
| Single-owner passcode (`CYPHER_PASSCODE`) | Zero auth friction while building core agent | Not suited for multi-user deployments or fine-grained per-device revocation yet |
| Sequential step execution | Simple, predictable, easy to fail-closed | Cannot run independent steps in parallel or pass outputs between steps yet |
| `Base.metadata.create_all()` | Fast bootstrap for early schema | Does not track schema migrations (Alembic needed once schema stabilizes) |
| Best-effort DB fallback | Agent stays usable during DB downtime | If DB is offline, audit logs are dropped (only a warning is logged) |

---

## 6. Quick Talking Points / FAQ for Technical Reviews

- **"Why isn't the LLM calling tools with function-calling directly in a loop?"**  
  To minimize latency and API cost. Cypher asks for *one* complete structured JSON plan up front, validates the entire plan locally, and executes it without per-step round trips to the LLM.
- **"Where does the MCP server fit in?"**  
  `central_server/database/registry_service.py` is already structured as the exact narrow read/write boundary (no raw SQL exposed). Wrapping those functions in an MCP server is a clean drop-in upgrade.
- **"What happens if the LLM hallucinates a script name or extra parameter?"**  
  `validate_step()` catches it before any step executes, rejects the whole plan, and logs the failure in `execution_logs`.
- **"Why doesn't `scripts` store `module_path` and `function_name`?"**  
  `TASK_REGISTRY` in `local_agent/tasks.py` is the single source of truth for executable handlers and metadata. Keeping callable references strictly in Python avoids dead columns and prevents DB tampering from importing arbitrary code.
- **"How does voice fit in?"**  
  `voice_client/` is the planned local speech-to-text frontend (Faster-Whisper) that will transcribe audio to text and call the same FastAPI `/agent/execute` endpoint (or CLI runner) without changing the server or executor.
