"""LLM Planner — uses Qwen 1.7B to choose registered tasks and return a JSON plan."""

import json
from ollama import chat

from central_server.database.registry_service import get_enabled_capabilities
from local_agent.executor import ExecutionPlan
from local_agent.tasks import TASK_REGISTRY, get_desktop_dir

MODEL = "qwen3:1.7b"


def _build_capabilities_summary() -> str:
    """Load enabled tasks from PostgreSQL (falling back to TASK_REGISTRY if needed)."""
    try:
        db_caps = get_enabled_capabilities()
    except Exception:
        db_caps = []

    if db_caps:
        lines: list[str] = []
        for cap in db_caps:
            params_desc = ", ".join(f"{k} ({v})" for k, v in cap["parameters"].items())
            lines.append(
                f"- script_id: {cap['script_id']}\n"
                f"  description: {cap['description']}\n"
                f"  parameters: {params_desc}\n"
                f"  required: {cap['required']}"
            )
        return "\n".join(lines)

    lines = []
    for spec in TASK_REGISTRY.values():
        params_desc = ", ".join(f"{k} ({v})" for k, v in spec.parameters.items())
        lines.append(
            f"- script_id: {spec.script_id}\n"
            f"  description: {spec.description}\n"
            f"  parameters: {params_desc}\n"
            f"  required: {list(spec.required)}"
        )
    return "\n".join(lines)


def _get_desktop_snapshot() -> str:
    """Give the LLM real Desktop and Projects folder names so it picks valid names."""
    desktop = get_desktop_dir()
    desktop_folders = sorted(p.name for p in desktop.iterdir() if p.is_dir())
    projects_dir = desktop / "Projects"
    projects_folders = (
        sorted(p.name for p in projects_dir.iterdir() if p.is_dir())
        if projects_dir.is_dir()
        else []
    )
    return json.dumps(
        {
            "desktop_folders": desktop_folders,
            "projects_subfolders": projects_folders,
        }
    )


def create_execution_plan(user_request: str) -> ExecutionPlan:
    """Send user request + available task definitions to Qwen 1.7B in one call."""
    capabilities = _build_capabilities_summary()
    snapshot = _get_desktop_snapshot()

    system_prompt = (
        "You are the planner for Cypher. You NEVER execute commands yourself.\n"
        "Your ONLY job is to map the user's request to a JSON execution plan using ONLY "
        "the registered script_ids below.\n\n"
        "Rules:\n"
        "1. Use ONLY script_ids from the Registered Tasks list.\n"
        "2. Populate required parameters accurately.\n"
        "3. If the request cannot be handled by any registered task, return steps=[] "
        "and explain why in cannot_handle_reason.\n\n"
        f"Registered Tasks:\n{capabilities}\n\n"
        f"Current Desktop Folders:\n{snapshot}"
    )

    response = chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_request},
        ],
        think=False,
        format=ExecutionPlan.model_json_schema(),
        options={"num_ctx": 4096, "temperature": 0.0},
    )
    return ExecutionPlan.model_validate_json(response.message.content)
