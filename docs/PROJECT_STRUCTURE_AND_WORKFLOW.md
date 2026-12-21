# Cypher (Mini JARVIS) — Project Structure & Workflow

This document maps out the current codebase (`version="0.4.0"`) and illustrates how requests flow through the system using Mermaid diagrams.

---

## 1. Repository Structure

```text
Cypher_backend/
├── .env                              # Local environment variables (not committed)
├── .env.example                      # Template for required environment variables
├── .gitignore                        # Git ignore rules
├── README.md                         # Brief top-level project summary
├── Report.txt                        # Long-term architecture specification & design notes
├── requirements.txt                  # Python dependencies
│
├── central_server/                   # FastAPI server, auth, config, and PostgreSQL layer
│   ├── __init__.py
│   ├── config.py                     # Loads .env (OWNER_NAME, CYPHER_PASSCODE); fails fast if unset
│   ├── main.py                       # FastAPI entrypoint, health route (/), and /verify
│   │
│   ├── agent/                        # Placeholder package (empty — reserved for future MCP/agent modules)
│   │   └── __init__.py
│   │
│   ├── api/                          # HTTP routes, auth dependency, and Pydantic schemas
│   │   ├── __init__.py
│   │   ├── agent.py                  # /agent/* routes (capabilities, logs, plan, execute)
│   │   ├── dependencies.py           # verify_owner dependency checking X-Cypher-Passcode header
│   │   ├── messages.py               # /messages/* routes (save and list user prompts)
│   │   └── schemas.py                # Request/response Pydantic models
│   │
│   ├── database/                     # SQLAlchemy ORM, connection management, seeding, and scoped queries
│   │   ├── __init__.py
│   │   ├── connection.py             # SQLAlchemy engine, SessionLocal, Base, and get_db()
│   │   ├── init_db.py                # Standalone script to create PostgreSQL tables
│   │   ├── models.py                 # 6 ORM models (Message, Category, Script, Parameter, Permission, ExecutionLog)
│   │   ├── registry_service.py       # Narrow, parameterized DB helpers (future MCP boundary)
│   │   └── seed_scripts.py           # Idempotent seeder syncing local_agent.tasks.TASK_REGISTRY to PostgreSQL
│   │
│   └── services/                     # Shared server/CLI services
│       ├── __init__.py
│       └── owner_auth.py             # Constant-time passcode check via hmac.compare_digest()
│
├── local_agent/                      # Planning, validation, execution, and interactive CLI
│   ├── __init__.py
│   ├── tasks.py                      # Registered safe local handlers (TASK_REGISTRY) & path guards
│   ├── planner.py                    # Single-call LLM planner using local Ollama (qwen3:1.7b)
│   ├── executor.py                   # Plan validation, confirmation gate, step execution, audit logging
│   ├── run_agent.py                  # Interactive CLI runner (verify -> prompt -> plan -> execute)
│   └── open_folder_agent.py          # Earlier standalone prototype (prints PowerShell commands only)
│
├── voice_client/                     # Placeholder folder (empty — reserved for Faster-Whisper STT client)
└── docs/                             # Project documentation
```

### Key File Responsibilities

| Path | Role | Status |
|---|---|---|
| `central_server/main.py` | FastAPI app bootstrap (`/` health check, `/verify`, router mounts) | Active |
| `central_server/config.py` | Environment loading and fail-fast check for `CYPHER_PASSCODE` | Active |
| `central_server/services/owner_auth.py` | Constant-time passcode verification shared by CLI and API | Active |
| `central_server/api/dependencies.py` | `X-Cypher-Passcode` header security dependency (`verify_owner`) | Active |
| `central_server/api/messages.py` | Persist and fetch user prompt messages (`POST/GET /messages/`) | Active |
| `central_server/api/agent.py` | Expose capabilities, logs, dry-run planning, and execution | Active |
| `central_server/api/schemas.py` | Pydantic validation for all API payloads and responses | Active |
| `central_server/database/connection.py` | PostgreSQL engine (`pool_pre_ping=True`) and session factory | Active |
| `central_server/database/models.py` | SQLAlchemy 2.0 ORM definitions (6 tables) | Active |
| `central_server/database/registry_service.py` | Scoped DB access layer (designed to sit behind an MCP server later) | Active |
| `central_server/database/init_db.py` | Creates missing DB tables using `Base.metadata.create_all` | Active |
| `central_server/database/seed_scripts.py` | Idempotently syncs `TASK_REGISTRY` categories, scripts, parameters, and permissions | Active |
| `local_agent/tasks.py` | `TASK_REGISTRY` with 4 safe desktop/browser functions | Active |
| `local_agent/planner.py` | Calls Ollama `qwen3:1.7b` with JSON schema to build `ExecutionPlan` | Active |
| `local_agent/executor.py` | Validates full plan, enforces permissions/confirmations, executes, logs | Active |
| `local_agent/run_agent.py` | Interactive terminal interface with 3-attempt passcode lock | Active |
| `local_agent/open_folder_agent.py` | Standalone folder-matching helper (non-executing prototype) | Legacy prototype |
| `central_server/agent/` | Reserved for server-side agent / MCP integration | Empty placeholder |
| `voice_client/` | Reserved for local speech recognition (Faster-Whisper) | Empty placeholder |

---

## 2. High-Level System Architecture

```mermaid
flowchart TD
    User["User (Owner)"]

    subgraph Clients["Entrypoints"]
        CLI["Interactive CLI (local_agent/run_agent.py)"]
        HTTP["HTTP Client / Future Voice or UI Client"]
    end

    subgraph Server["Central Server (FastAPI)"]
        Verify["POST /verify & verify_owner (X-Cypher-Passcode)"]
        MsgAPI["/messages/ (api/messages.py)"]
        AgentAPI["/agent/* (api/agent.py)"]
        AuthSvc["owner_auth.py (hmac.compare_digest)"]
    end

    subgraph Agent["Local Agent (local_agent/)"]
        Planner["planner.py (build prompt + Desktop snapshot)"]
        Executor["executor.py (validate, confirm, execute, log)"]
        Tasks["tasks.py (TASK_REGISTRY + path/URL guards)"]
    end

    subgraph Data["Data & Model Layer"]
        RegSvc["registry_service.py (scoped DB queries)"]
        PG[("PostgreSQL (6 tables)")]
        Ollama["Local Ollama Runtime (qwen3:1.7b)"]
    end

    subgraph OS["Local Windows Environment"]
        Explorer["File Explorer / Desktop Filesystem"]
        Browser["Default Web Browser"]
    end

    User --> CLI
    User --> HTTP

    HTTP --> Verify
    Verify --> AuthSvc
    Verify --> MsgAPI
    Verify --> AgentAPI

    CLI --> AuthSvc
    CLI --> Planner
    CLI --> Executor
    CLI --> RegSvc

    MsgAPI --> RegSvc
    AgentAPI --> RegSvc
    AgentAPI --> Planner
    AgentAPI --> Executor

    Planner --> RegSvc
    Planner --> Ollama
    Planner --> Explorer

    Executor --> RegSvc
    Executor --> Tasks

    RegSvc --> PG
    Tasks --> Explorer
    Tasks --> Browser
```

---

## 3. Core Workflows

### 3.1 Interactive CLI Workflow (`local_agent/run_agent.py`)

```mermaid
sequenceDiagram
    actor Owner
    participant CLI as run_agent.py
    participant Auth as owner_auth.py
    participant DB as registry_service.py / PostgreSQL
    participant Planner as planner.py
    participant LLM as Ollama (qwen3:1.7b)
    participant Exec as executor.py
    participant Tasks as tasks.py

    Owner->>CLI: Start run_agent.py
    loop Up to 3 attempts
        CLI->>Owner: Prompt passcode (getpass)
        Owner-->>CLI: Passcode
        CLI->>Auth: verify_passcode()
        Auth-->>CLI: True / False
    end
    Note over CLI: Stops immediately if all 3 attempts fail

    loop Command loop until "exit"
        Owner->>CLI: Enter natural language request
        CLI->>DB: save_message(user_input)
        DB-->>CLI: message_id (best-effort)
        CLI->>Planner: create_execution_plan(user_input)
        Planner->>DB: get_enabled_capabilities()
        DB-->>Planner: Enabled & permitted scripts (or fallback to TASK_REGISTRY)
        Planner->>Planner: Snapshot Desktop & Projects folder names
        Planner->>LLM: chat(system_prompt + user_request, schema=ExecutionPlan)
        LLM-->>Planner: Structured JSON ExecutionPlan
        Planner-->>CLI: ExecutionPlan

        alt plan.steps is empty
            CLI->>DB: log_execution(status="failed", reason)
            CLI-->>Owner: Display cannot_handle_reason
        else plan.steps has 1+ steps
            CLI->>Exec: execute_plan(plan, interactive=True, message_id)
            Exec->>Exec: Validate ALL steps against TASK_REGISTRY & DB policy
            alt Step requires confirmation
                Exec->>Owner: Confirm step? [y/N]
                Owner-->>Exec: y / n
            end
            Exec->>Tasks: handler(**params)
            Tasks-->>Exec: Result string
            Exec->>DB: log_execution(status, duration_ms, result/error)
            Exec-->>CLI: Completion report
            CLI-->>Owner: Print [OK] / [FAIL] / [SKIP] summary
        end
    end
```

### 3.2 REST API Execution & Two-Step Confirmation Workflow (`POST /agent/execute`)

The API runs non-interactively (`interactive=False`), so any step whose policy sets `requires_confirmation=True` (such as `create_folder`) pauses and instructs the caller to re-submit with `confirm=true`.

```mermaid
sequenceDiagram
    actor Client as HTTP Client
    participant API as FastAPI (/agent/execute)
    participant Auth as verify_owner Dependency
    participant DB as PostgreSQL
    participant Planner as planner.py (Ollama)
    participant Exec as executor.py

    Client->>API: POST /agent/execute (X-Cypher-Passcode, {prompt})
    API->>Auth: Verify header passcode
    alt Invalid or missing passcode
        Auth-->>Client: 401 Unauthorized
    end

    API->>DB: Save prompt in messages table (or verify message_id)
    alt Caller supplied prompt (no pre-built plan)
        API->>Planner: create_execution_plan(prompt)
        Planner-->>API: ExecutionPlan (or 503 if planner fails)
    end

    API->>Exec: execute_plan(plan, confirm_destructive=True, interactive=False)
    Exec->>Exec: Validate all steps & DB policies
    alt Step requires confirmation (confirm=false)
        Exec->>DB: Log "denied" for gated step, "skipped" for later steps
        Exec-->>API: confirmation_required=true, remaining_plan returned
        API-->>Client: 200 OK (confirmation_required=true, plan, remaining_plan)
        Note over Client: Client asks owner, then sends remaining_plan only
        Client->>API: POST /agent/execute ({plan: remaining_plan, message_id, confirm: true})
        API->>Exec: execute_plan(remaining_plan, confirm_destructive=False, interactive=False)
        Exec->>DB: Execute steps & write "success" / "failed" logs
        API-->>Client: 200 OK (overall_success=true, completed, log_ids)
    else No confirmation needed
        Exec->>DB: Execute steps & write audit logs
        API-->>Client: 200 OK (overall_success, completed, failed, skipped, log_ids)
    end
```

### 3.3 Plan Validation & Execution Logic (`local_agent/executor.py`)

```mermaid
flowchart TD
    Start(["execute_plan(plan)"]) --> HasSteps{"plan.steps non-empty?"}
    HasSteps -- No --> LogEmpty["Log status='failed' (No executable steps)"]
    LogEmpty --> ReturnFail(["Return overall_success=False"])

    HasSteps -- Yes --> ValidateAll["Validate every step before running anything"]
    ValidateAll --> CheckID{"script_id in TASK_REGISTRY?"}
    CheckID -- No --> RecordValErr["Append to failed & log 'failed'"]
    CheckID -- Yes --> CheckPolicy{"DB policy allows & enabled? (if DB reachable)"}
    CheckPolicy -- No --> RecordValErr
    CheckPolicy -- Yes --> CheckParams{"Keys valid & required params present?"}
    CheckParams -- No --> RecordValErr
    CheckParams -- Yes --> AddValid["Append to validated"]
    RecordValErr --> MoreVal{"More steps to validate?"}
    AddValid --> MoreVal
    MoreVal -- Yes --> ValidateAll
    MoreVal -- No --> AnyValErr{"Any failed steps?"}
    AnyValErr -- Yes --> SkipValid["Mark all validated steps 'skipped' & log"]
    SkipValid --> ReturnFail
    AnyValErr -- No --> NextStep["Take next validated step"]
    NextStep --> NeedConfirm{"requires_confirmation AND confirm_destructive?"}
    NeedConfirm -- Yes --> IsInteractive{"interactive=True?"}
    IsInteractive -- No --> DenyAPI["Set confirmation_required=True; log 'denied'; skip rest"]
    DenyAPI --> ReturnReport(["Return report"])
    IsInteractive -- Yes --> AskUser["Prompt user [y/N]"]
    AskUser -- No --> DenyCLI["Log 'denied'; skip rest"]
    DenyCLI --> ReturnReport
    AskUser -- Yes --> RunHandler

    NeedConfirm -- No --> RunHandler["Run spec.handler(**params) & measure duration_ms"]
    RunHandler --> Ok{"Succeeded?"}
    Ok -- Yes --> LogOK["Append completed; log status='success'"]
    LogOK --> HasNext{"More steps?"}
    HasNext -- Yes --> NextStep
    HasNext -- No --> ReturnReport
    Ok -- No --> LogFail["Append failed; log status='failed'; skip rest"]
    LogFail --> ReturnReport
```

---

## 4. Database Schema (PostgreSQL)

Defined in `central_server/database/models.py` (6 tables).

```mermaid
erDiagram
    MESSAGES {
        int id PK
        text content
        timestamptz created_at
    }

    CATEGORIES {
        int id PK
        string name UK
        text description
        timestamptz created_at
    }

    SCRIPTS {
        string id PK
        string script_name
        text description
        int category_id FK
        bool is_enabled
        timestamptz created_at
    }

    PARAMETERS {
        int id PK
        string script_id FK
        string parameter_name
        string data_type
        bool is_required
        text description
        string default_value
    }

    PERMISSIONS {
        int id PK
        string script_id FK "unique"
        bool is_allowed
        bool requires_confirmation
        string risk_level
        text notes
    }

    EXECUTION_LOGS {
        int id PK
        string script_id FK "nullable"
        int message_id FK "nullable"
        json parameters
        string execution_status
        text summary
        text result
        text error_message
        int duration_ms
        json timings
        timestamptz executed_at
    }

    CATEGORIES ||--o{ SCRIPTS : "groups (RESTRICT)"
    SCRIPTS ||--o{ PARAMETERS : "defines (CASCADE)"
    SCRIPTS ||--o| PERMISSIONS : "governed by (CASCADE)"
    SCRIPTS ||--o{ EXECUTION_LOGS : "records (RESTRICT)"
    MESSAGES ||--o{ EXECUTION_LOGS : "triggers (SET NULL)"
```

---

## 5. REST API Surface

All protected routes require the `X-Cypher-Passcode` HTTP header matching `CYPHER_PASSCODE` from `.env`.

| Method | Endpoint | Auth Required | Purpose |
|---|---|---|---|
| `GET` | `/` | No | Health check (`{"message": "Mini JARVIS is running!", "status": "healthy"}`) |
| `POST` | `/verify` | Body passcode | Check owner passcode and return owner greeting |
| `POST` | `/messages/` | `X-Cypher-Passcode` | Save a user prompt message (`201 Created`) |
| `GET` | `/messages/?limit=50` | `X-Cypher-Passcode` | List stored prompts newest-first (`limit` 1–200) |
| `GET` | `/agent/capabilities` | `X-Cypher-Passcode` | List enabled and permitted scripts from PostgreSQL |
| `GET` | `/agent/logs?limit=20` | `X-Cypher-Passcode` | Return recent `execution_logs` rows (`limit` 1–100) |
| `POST` | `/agent/plan` | `X-Cypher-Passcode` | Run LLM planner only (dry run, no execution) |
| `POST` | `/agent/execute` | `X-Cypher-Passcode` | Plan (if `plan` omitted), validate, execute (respecting `confirm`), and log |

---

## 6. Local Setup & Run Commands

```powershell
# 1. Configure environment variables
Copy-Item .env.example .env
# Edit .env: set DATABASE_URL, OWNER_NAME, and CYPHER_PASSCODE

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Ensure Ollama is running with the planner model
ollama pull qwen3:1.7b

# 4. Create tables and seed the capability registry
python -m central_server.database.init_db
python -m central_server.database.seed_scripts

# 5a. Run the FastAPI central server
uvicorn central_server.main:app --reload

# 5b. Or run the interactive local CLI agent
python -m local_agent.run_agent
```
