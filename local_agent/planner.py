"""LLM Planner — uses Qwen 1.7B to choose registered tasks and return a JSON plan."""

import json
import time
from ollama import chat

from central_server.database.registry_service import get_enabled_capabilities
from local_agent.executor import ExecutionPlan
from local_agent.tasks import TASK_REGISTRY, get_desktop_dir

MODEL = "qwen3:1.7b"


def _elapsed_ms(start: float) -> int:
    """Return elapsed wall-clock time since start in integer milliseconds."""
    return int((time.perf_counter() - start) * 1000)


def _build_capabilities_summary() -> tuple[str, int]:
    """Load enabled tasks from PostgreSQL (falling back to TASK_REGISTRY if needed).

    Returns (formatted_capabilities_text, db_retrieval_ms).
    """
    t_db = time.perf_counter()
    try:
        db_caps = get_enabled_capabilities()
    except Exception:
        db_caps = []
    db_retrieval_ms = _elapsed_ms(t_db)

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
        return "\n".join(lines), db_retrieval_ms

    lines = []
    for spec in TASK_REGISTRY.values():
        params_desc = ", ".join(f"{k} ({v})" for k, v in spec.parameters.items())
        lines.append(
            f"- script_id: {spec.script_id}\n"
            f"  description: {spec.description}\n"
            f"  parameters: {params_desc}\n"
            f"  required: {list(spec.required)}"
        )
    return "\n".join(lines), db_retrieval_ms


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


def create_execution_plan_with_metrics(
    user_request: str,
) -> tuple[ExecutionPlan, dict[str, int]]:
    """Generate a JSON execution plan in one LLM call and return stage timings (ms)."""
    t_plan_start = time.perf_counter()

    capabilities, db_retrieval_ms = _build_capabilities_summary()

    t_prompt = time.perf_counter()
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
    prompt_build_ms = _elapsed_ms(t_prompt)

    t_llm = time.perf_counter()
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
    plan = ExecutionPlan.model_validate_json(response.message.content)
    llm_ms = _elapsed_ms(t_llm)

    timings = {
        "db_retrieval_ms": db_retrieval_ms,
        "prompt_build_ms": prompt_build_ms,
        "llm_ms": llm_ms,
        "planning_total_ms": _elapsed_ms(t_plan_start),
    }
    return plan, timings


def create_execution_plan(user_request: str) -> ExecutionPlan:
    """Send user request + available task definitions to Qwen 1.7B in one call."""
    plan, _ = create_execution_plan_with_metrics(user_request)
    return plan
