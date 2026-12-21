# Cypher (Mini JARVIS)

A single-owner personal desktop AI assistant backend built with **FastAPI**, **PostgreSQL**, **SQLAlchemy**, and a local **Ollama (`qwen3:1.7b`)** planner.

Natural-language commands are converted into a structured JSON execution plan in a single LLM call, validated locally against registered tasks and database permissions, confirmed when required, executed safely on Windows, and audited in PostgreSQL.

## Current Version

`0.4.0` — Text → Plan → Validate → Confirm → Execute → Log pipeline working via both the REST API and interactive CLI.

## Project Structure

```text
Cypher_backend/
├── central_server/
│   ├── agent/                  # Reserved for future MCP / server agent modules
│   ├── api/
│   │   ├── agent.py            # /agent/* routes (capabilities, logs, plan, execute)
│   │   ├── dependencies.py     # X-Cypher-Passcode auth dependency
│   │   ├── messages.py         # /messages/* routes (save & list prompts)
│   │   └── schemas.py          # Pydantic request/response schemas
│   ├── database/
│   │   ├── connection.py       # SQLAlchemy engine, SessionLocal, get_db()
│   │   ├── init_db.py          # Creates PostgreSQL tables
│   │   ├── models.py           # 6 ORM tables (messages, categories, scripts, parameters, permissions, execution_logs)
│   │   ├── registry_service.py # Scoped DB access helpers (future MCP boundary)
│   │   └── seed_scripts.py     # Idempotent seeder driven by local_agent.tasks.TASK_REGISTRY
│   ├── services/
│   │   └── owner_auth.py       # Constant-time passcode check (hmac.compare_digest)
│   ├── config.py               # .env loader with fail-fast passcode check
│   └── main.py                 # FastAPI entrypoint (/, /verify, routers)
├── local_agent/
│   ├── tasks.py                # Single source of truth for registered tasks & safety guards
│   ├── planner.py              # Single-call Ollama (qwen3:1.7b) JSON planner
│   ├── executor.py             # Plan validator, confirmation gate, executor, audit logger
│   ├── run_agent.py            # Interactive CLI runner
│   └── open_folder_agent.py    # Legacy non-executing prototype
├── voice_client/               # Reserved for future Faster-Whisper STT client
├── docs/                       # Detailed architecture, workflow, and roadmap docs
├── .env.example
├── requirements.txt
└── Report.txt                  # Long-term architecture specification
```

## Quick Setup

1. **Create and configure `.env`**
   ```powershell
   Copy-Item .env.example .env
   ```
   Fill in `DATABASE_URL`, `OWNER_NAME`, and `CYPHER_PASSCODE`.

2. **Install dependencies**
   ```powershell
   pip install -r requirements.txt
   ```

3. **Pull the local planner model (Ollama)**
   ```powershell
   ollama pull qwen3:1.7b
   ```

4. **Initialize PostgreSQL tables and seed capabilities**
   ```powershell
   python -m central_server.database.init_db
   python -m central_server.database.seed_scripts
   ```

   > If upgrading from an earlier schema, update PostgreSQL accordingly:
   > ```sql
   > DROP TABLE IF EXISTS devices;
   > ALTER TABLE scripts DROP COLUMN IF EXISTS module_path, DROP COLUMN IF EXISTS function_name;
   > ALTER TABLE execution_logs ADD COLUMN IF NOT EXISTS timings JSON;
   > ```

## Running Cypher

- **Start the FastAPI central server:**
  ```powershell
  uvicorn central_server.main:app --reload
  ```
- **Run the interactive CLI agent:**
  ```powershell
  python -m local_agent.run_agent
  ```

## API Endpoints

Protected routes require the `X-Cypher-Passcode` header matching `CYPHER_PASSCODE`.

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/` | No | Health check |
| `POST` | `/verify` | Body passcode | Verify owner passcode |
| `POST` | `/messages/` | Header | Save a user prompt message |
| `GET` | `/messages/` | Header | List stored prompts (newest first) |
| `GET` | `/agent/capabilities` | Header | List enabled and permitted scripts |
| `GET` | `/agent/logs` | Header | List recent execution logs |
| `POST` | `/agent/plan` | Header | Generate a JSON execution plan (dry run) |
| `POST` | `/agent/execute` | Header | Plan/execute a task with confirmation gating and audit logs |

## Registered Tasks

Defined once in `local_agent/tasks.py` (`TASK_REGISTRY`) and synced to PostgreSQL by `seed_scripts.py`:

- `open_folder` — Open an existing folder on Desktop (or 1 level inside) in File Explorer
- `list_folders` — List subfolders on Desktop or inside a Desktop subfolder
- `create_folder` — Create a folder inside Desktop (requires confirmation)
- `open_url` — Open an `http://` or `https://` URL in the default browser

## Documentation

- [Project Structure & Workflow](docs/PROJECT_STRUCTURE_AND_WORKFLOW.md) — Directory breakdown, Mermaid workflow diagrams, ER diagram, and setup details
- [Technical Architecture Guide](docs/TECHNICAL_ARCHITECTURE_GUIDE.md) — Layer-by-layer walkthrough, example trace, security model, and trade-offs
- [Roadmap](docs/ROADMAP.md) — Completed work, known gaps, and planned phases
- [Report.txt](Report.txt) — Original architecture specification
