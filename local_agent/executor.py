"""Local plan validator and executor.

Validates every step produced by the LLM against TASK_REGISTRY and PostgreSQL
permissions before running any local function, and records execution_logs.
"""

import json
import logging
import time
from typing import Any
from pydantic import BaseModel

from central_server.database.registry_service import get_script_policy, log_execution
from local_agent.tasks import TASK_REGISTRY, TaskSpec

logger = logging.getLogger(__name__)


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


def _record_log_safe(log_ids: list[int] | None = None, **kwargs: Any) -> int | None:
    """Persist an ExecutionLog entry without crashing execution if DB is offline."""
    try:
        log_id = log_execution(**kwargs)
        if log_ids is not None:
            log_ids.append(log_id)
        return log_id
    except Exception as exc:
        logger.warning("Failed to write execution_logs entry: %s", exc)
        return None


def _parse_default_value(raw: str, data_type: str) -> Any:
    """Convert a string default_value from ParameterSpec into its declared Python type."""
    dtype = data_type.strip().lower()
    if dtype in ("string", "str"):
        return raw
    if dtype in ("integer", "int"):
        return int(raw)
    if dtype in ("float", "number"):
        return float(raw)
    if dtype in ("boolean", "bool"):
        lowered = raw.strip().lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
        raise ValueError(f"Invalid boolean default_value: '{raw}'")
    if dtype in ("list", "array"):
        parsed = json.loads(raw)
        if not isinstance(parsed, list):
            raise ValueError(f"Invalid list default_value: '{raw}'")
        return parsed
    if dtype in ("dict", "object"):
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError(f"Invalid dict default_value: '{raw}'")
        return parsed
    raise ValueError(f"Unsupported parameter data_type: '{data_type}'")


def _matches_data_type(value: Any, data_type: str) -> bool:
    """Strictly check whether value matches the declared ParameterSpec data_type."""
    dtype = data_type.strip().lower()
    if dtype in ("string", "str"):
        return isinstance(value, str)
    if dtype in ("integer", "int"):
        return isinstance(value, int) and not isinstance(value, bool)
    if dtype in ("float", "number"):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if dtype in ("boolean", "bool"):
        return isinstance(value, bool)
    if dtype in ("list", "array"):
        return isinstance(value, list)
    if dtype in ("dict", "object"):
        return isinstance(value, dict)
    raise ValueError(f"Unsupported parameter data_type: '{data_type}'")


def validate_step(step: PlanStep) -> tuple[TaskSpec, dict[str, Any], bool]:
    """Validate script_id, DB policy, parameter keys, defaults, required flags, and types."""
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

    for p_spec in spec.parameter_specs:
        value = params.get(p_spec.name)
        if value is None and p_spec.default_value is not None:
            value = _parse_default_value(p_spec.default_value, p_spec.data_type)
            params[p_spec.name] = value

        if p_spec.is_required:
            if value is None or (isinstance(value, str) and not value.strip()):
                raise ValueError(
                    f"Missing required parameter '{p_spec.name}' for '{spec.script_id}'"
                )

        if value is not None and not _matches_data_type(value, p_spec.data_type):
            raise ValueError(
                f"Invalid type for parameter '{p_spec.name}' of '{spec.script_id}': "
                f"expected {p_spec.data_type}, got {type(value).__name__}"
            )

    return spec, params, requires_confirmation


def execute_plan(
    plan: ExecutionPlan,
    confirm_destructive: bool = True,
    message_id: int | None = None,
    interactive: bool = True,
) -> dict[str, Any]:
    """Validate and execute a plan step-by-step, logging outcomes to PostgreSQL."""
    completed: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    log_ids: list[int] = []
    confirmation_required = False
    remaining_plan: dict[str, Any] | None = None
    t_exec_start = time.perf_counter()
    validation_ms = 0
    execution_ms = 0
    confirmation_wait_ms = 0

    if not plan.steps:
        reason = plan.cannot_handle_reason or "No executable steps in plan."
        _record_log_safe(
            log_ids,
            script_id=None,
            parameters={},
            execution_status="failed",
            summary=f"Failed: No executable steps — {reason}",
            error_message=reason,
            message_id=message_id,
        )
        return {
            "completed": completed,
            "failed": failed,
            "skipped": skipped,
            "log_ids": log_ids,
            "overall_success": False,
            "confirmation_required": False,
            "remaining_plan": None,
            "message": reason,
            "timings_ms": {
                "validation_ms": 0,
                "execution_ms": 0,
                "confirmation_wait_ms": 0,
                "executor_total_ms": int((time.perf_counter() - t_exec_start) * 1000),
            },
        }

    def _skip_remaining(start_idx: int, reason: str) -> None:
        for rem_step, rem_spec, rem_params, _ in validated[start_idx:]:
            skipped.append({"step_id": rem_step.step_id, "script_id": rem_spec.script_id, "reason": reason})
            _record_log_safe(
                log_ids,
                script_id=rem_spec.script_id,
                parameters=rem_params,
                execution_status="skipped",
                summary=f"Skipped: '{rem_spec.script_id}' skipped — {reason}",
                error_message=reason,
                message_id=message_id,
            )

    # Validate every step before executing anything so all errors are reported together
    t_val_start = time.perf_counter()
    validated: list[tuple[PlanStep, TaskSpec, dict[str, Any], bool]] = []
    for step in plan.steps:
        try:
            spec, params, needs_confirm = validate_step(step)
            validated.append((step, spec, params, needs_confirm))
        except Exception as exc:
            error_text = str(exc)
            failed.append({"step_id": step.step_id, "script_id": step.script_id, "error": error_text})
            _record_log_safe(
                log_ids,
                script_id=step.script_id if step.script_id in TASK_REGISTRY else None,
                parameters=dict(step.parameters or {}),
                execution_status="failed",
                summary=f"Failed: Validation failed for '{step.script_id}' — {error_text}",
                error_message=error_text,
                message_id=message_id,
            )
    validation_ms = int((time.perf_counter() - t_val_start) * 1000)

    if failed:
        failed_ids = ", ".join(str(item["step_id"]) for item in failed)
        _skip_remaining(0, f"Plan rejected during validation (failed step(s): {failed_ids}).")
        return {
            "completed": completed,
            "failed": failed,
            "skipped": skipped,
            "log_ids": log_ids,
            "overall_success": False,
            "confirmation_required": False,
            "remaining_plan": None,
            "message": "Plan rejected during validation.",
            "timings_ms": {
                "validation_ms": validation_ms,
                "execution_ms": 0,
                "confirmation_wait_ms": 0,
                "executor_total_ms": int((time.perf_counter() - t_exec_start) * 1000),
            },
        }

    # Execute validated steps in order; stop on confirmation block or failure
    for idx, (step, spec, params, needs_confirm) in enumerate(validated):
        if needs_confirm and confirm_destructive:
            if not interactive:
                # Non-interactive callers (e.g. FastAPI) must resend remaining_plan with confirm=true
                confirmation_required = True
                reason = "Confirmation required (resend remaining_plan with confirm=true to execute)"
                remaining_plan = {
                    "steps": [
                        {
                            "step_id": rem_step.step_id,
                            "script_id": rem_spec.script_id,
                            "parameters": rem_params,
                        }
                        for rem_step, rem_spec, rem_params, _ in validated[idx:]
                    ],
                    "cannot_handle_reason": "",
                }
                skipped.append({"step_id": step.step_id, "script_id": spec.script_id, "reason": reason})
                _record_log_safe(
                    log_ids,
                    script_id=spec.script_id,
                    parameters=params,
                    execution_status="denied",
                    summary=f"Denied: '{spec.script_id}' requires confirmation before execution",
                    error_message=reason,
                    message_id=message_id,
                )
                _skip_remaining(idx + 1, "Confirmation required for prior step.")
                break

            t_wait = time.perf_counter()
            answer = input(
                f"Confirm step {step.step_id} ({spec.script_id} {params})? [y/N]: "
            ).strip().lower()
            confirmation_wait_ms += int((time.perf_counter() - t_wait) * 1000)
            if answer not in ("y", "yes"):
                skipped.append({"step_id": step.step_id, "script_id": spec.script_id, "reason": "Denied by user"})
                _record_log_safe(
                    log_ids,
                    script_id=spec.script_id,
                    parameters=params,
                    execution_status="denied",
                    summary=f"Denied: User declined confirmation for '{spec.script_id}'",
                    error_message="User declined confirmation.",
                    message_id=message_id,
                )
                _skip_remaining(idx + 1, "Prior step declined by user.")
                break

        t0 = time.perf_counter()
        try:
            output = spec.handler(**params)
            duration_ms = int((time.perf_counter() - t0) * 1000)
            execution_ms += duration_ms
            completed.append({"step_id": step.step_id, "script_id": spec.script_id, "output": output})
            _record_log_safe(
                log_ids,
                script_id=spec.script_id,
                parameters=params,
                execution_status="success",
                summary=f"Succeeded: '{spec.script_id}' completed in {duration_ms}ms — {output}",
                result=output,
                duration_ms=duration_ms,
                message_id=message_id,
            )
        except Exception as exc:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            execution_ms += duration_ms
            error_text = str(exc)
            failed.append({"step_id": step.step_id, "script_id": spec.script_id, "error": error_text})
            _record_log_safe(
                log_ids,
                script_id=spec.script_id,
                parameters=params,
                execution_status="failed",
                summary=f"Failed: '{spec.script_id}' failed after {duration_ms}ms — {error_text}",
                error_message=error_text,
                duration_ms=duration_ms,
                message_id=message_id,
            )
            _skip_remaining(idx + 1, "Prior step failed.")
            break

    executor_total_ms = max(
        0, int((time.perf_counter() - t_exec_start) * 1000) - confirmation_wait_ms
    )
    return {
        "completed": completed,
        "failed": failed,
        "skipped": skipped,
        "log_ids": log_ids,
        "overall_success": len(failed) == 0 and not confirmation_required,
        "confirmation_required": confirmation_required,
        "remaining_plan": remaining_plan,
        "timings_ms": {
            "validation_ms": validation_ms,
            "execution_ms": execution_ms,
            "confirmation_wait_ms": confirmation_wait_ms,
            "executor_total_ms": executor_total_ms,
        },
    }
