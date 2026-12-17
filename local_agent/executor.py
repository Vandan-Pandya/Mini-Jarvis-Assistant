"""Local plan validator and executor.

Validates every step produced by the LLM against TASK_REGISTRY and PostgreSQL
permissions before running any local function, and records execution_logs.
"""

import time
from typing import Any
from pydantic import BaseModel

from central_server.database.registry_service import get_script_policy, log_execution
from local_agent.tasks import TASK_REGISTRY, TaskSpec


class PlanStep(BaseModel):
    """One action step selected by the LLM."""

    step_id: int
    script_id: str
    parameters: dict[str, Any] = {}


class ExecutionPlan(BaseModel):
    """Structured multi-step execution plan returned by the LLM."""

    steps: list[PlanStep]
    cannot_handle_reason: str = ""


def _fetch_policy_safe(script_id: str) -> dict[str, Any] | None:
    """Read DB policy if PostgreSQL is available; return None if unavailable."""
    try:
        return get_script_policy(script_id)
    except Exception:
        return None


def _record_log_safe(**kwargs: Any) -> None:
    """Persist an ExecutionLog entry without crashing execution if DB is offline."""
    try:
        log_execution(**kwargs)
    except Exception:
        pass


def validate_step(step: PlanStep) -> tuple[TaskSpec, dict[str, Any], bool]:
    """Validate script_id, DB policy, required parameters, and parameter keys."""
    spec = TASK_REGISTRY.get(step.script_id)
    if spec is None:
        raise ValueError(f"Unknown script_id: '{step.script_id}'")

    policy = _fetch_policy_safe(step.script_id)
    requires_confirmation = spec.requires_confirmation
    if policy is not None:
        if not policy["is_enabled"]:
            raise ValueError(f"Script '{step.script_id}' is disabled in database.")
        if not policy["is_allowed"]:
            raise ValueError(f"Script '{step.script_id}' is not permitted.")
        requires_confirmation = policy["requires_confirmation"]

    params = dict(step.parameters or {})
    unknown_keys = set(params) - set(spec.parameters)
    if unknown_keys:
        raise ValueError(
            f"Unexpected parameters for '{spec.script_id}': {sorted(unknown_keys)}"
        )

    for req in spec.required:
        value = params.get(req)
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError(f"Missing required parameter '{req}' for '{spec.script_id}'")

    return spec, params, requires_confirmation


def execute_plan(
    plan: ExecutionPlan,
    confirm_destructive: bool = True,
    conversation_id: int | None = None,
    interactive: bool = True,
) -> dict[str, Any]:
    """Validate and execute a plan step-by-step, logging results to PostgreSQL."""
    completed: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    confirmation_required = False

    if not plan.steps:
        return {
            "completed": completed,
            "failed": failed,
            "skipped": skipped,
            "overall_success": False,
            "confirmation_required": False,
            "message": plan.cannot_handle_reason or "No executable steps in plan.",
        }

    # Validate the entire plan before executing anything
    validated: list[tuple[PlanStep, TaskSpec, dict[str, Any], bool]] = []
    for step in plan.steps:
        try:
            spec, params, needs_confirm = validate_step(step)
            validated.append((step, spec, params, needs_confirm))
        except Exception as exc:
            failed.append({"step_id": step.step_id, "script_id": step.script_id, "error": str(exc)})
            if step.script_id in TASK_REGISTRY:
                _record_log_safe(
                    script_id=step.script_id,
                    parameters=dict(step.parameters or {}),
                    execution_status="denied",
                    error_message=str(exc),
                    conversation_id=conversation_id,
                )
            return {
                "completed": completed,
                "failed": failed,
                "skipped": [
                    {"step_id": s.step_id, "script_id": s.script_id}
                    for s in plan.steps
                    if s.step_id != step.step_id
                ],
                "overall_success": False,
                "confirmation_required": False,
                "message": "Plan rejected during validation.",
            }

    # Execute validated steps in order; stop on failure
    for idx, (step, spec, params, needs_confirm) in enumerate(validated):
        if needs_confirm and confirm_destructive:
            if not interactive:
                # Non-interactive callers (e.g. FastAPI) must pass confirm=true explicitly
                confirmation_required = True
                reason = "Confirmation required (resend with confirm=true to execute)"
                skipped.append({"step_id": step.step_id, "script_id": spec.script_id, "reason": reason})
                _record_log_safe(
                    script_id=spec.script_id,
                    parameters=params,
                    execution_status="denied",
                    error_message=reason,
                    conversation_id=conversation_id,
                )
                continue

            answer = input(
                f"Confirm step {step.step_id} ({spec.script_id} {params})? [y/N]: "
            ).strip().lower()
            if answer not in ("y", "yes"):
                skipped.append({"step_id": step.step_id, "script_id": spec.script_id, "reason": "Denied by user"})
                _record_log_safe(
                    script_id=spec.script_id,
                    parameters=params,
                    execution_status="denied",
                    error_message="User declined confirmation.",
                    conversation_id=conversation_id,
                )
                continue

        t0 = time.perf_counter()
        try:
            output = spec.handler(**params)
            duration_ms = int((time.perf_counter() - t0) * 1000)
            completed.append({"step_id": step.step_id, "script_id": spec.script_id, "output": output})
            _record_log_safe(
                script_id=spec.script_id,
                parameters=params,
                execution_status="success",
                result=output,
                duration_ms=duration_ms,
                conversation_id=conversation_id,
            )
        except Exception as exc:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            failed.append({"step_id": step.step_id, "script_id": spec.script_id, "error": str(exc)})
            _record_log_safe(
                script_id=spec.script_id,
                parameters=params,
                execution_status="failed",
                error_message=str(exc),
                duration_ms=duration_ms,
                conversation_id=conversation_id,
            )
            for rem_step, rem_spec, rem_params, _ in validated[idx + 1 :]:
                skipped.append({"step_id": rem_step.step_id, "script_id": rem_spec.script_id, "reason": "Prior step failed"})
                _record_log_safe(
                    script_id=rem_spec.script_id,
                    parameters=rem_params,
                    execution_status="skipped",
                    error_message="Skipped because prior step failed.",
                    conversation_id=conversation_id,
                )
            break

    return {
        "completed": completed,
        "failed": failed,
        "skipped": skipped,
        "overall_success": len(failed) == 0 and not confirmation_required,
        "confirmation_required": confirmation_required,
    }
