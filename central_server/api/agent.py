"""Protected API routes for inspecting capabilities, logs, planning, and execution."""

import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from central_server.api.dependencies import verify_owner
from central_server.api.schemas import (
    AgentExecuteRequest,
    AgentExecuteResponse,
    AgentPlanRequest,
    AgentPlanResponse,
    AgentPlanStepSchema,
    StageTimingsSchema,
)
from central_server.database.connection import get_db
from central_server.database.models import Message
from central_server.database.registry_service import (
    get_enabled_capabilities,
    get_recent_executions,
    log_execution,
    update_execution_timings,
)
from local_agent.executor import ExecutionPlan, PlanStep, execute_plan
from local_agent.planner import create_execution_plan, create_execution_plan_with_metrics

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/agent",
    tags=["Agent"],
    dependencies=[Depends(verify_owner)],
)


@router.get("/capabilities")
def list_capabilities():
    """Return all enabled and permitted scripts registered in PostgreSQL."""
    return {"capabilities": get_enabled_capabilities()}


@router.get("/logs")
def list_execution_logs(limit: int = Query(default=20, ge=1, le=100)):
    """Return recent execution logs recorded in PostgreSQL."""
    return {"logs": get_recent_executions(limit=limit)}


@router.post("/plan", response_model=AgentPlanResponse)
def plan_task(data: AgentPlanRequest):
    """Generate a structured JSON execution plan via the LLM without running it."""
    try:
        plan = create_execution_plan(data.prompt)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Planner unavailable: {exc}",
        )

    return AgentPlanResponse(
        steps=[
            AgentPlanStepSchema(
                step_id=s.step_id,
                script_id=s.script_id,
                parameters=s.parameters,
            )
            for s in plan.steps
        ],
        cannot_handle_reason=plan.cannot_handle_reason,
    )


@router.post("/execute", response_model=AgentExecuteResponse)
def execute_task(
    data: AgentExecuteRequest,
    db: Session = Depends(get_db),
):
    """Store the user prompt (if supplied), plan if needed, execute, and log outcomes."""
    t_command_start = time.perf_counter()
    plan_timings: dict[str, int | None] = {
        "db_retrieval_ms": None,
        "prompt_build_ms": None,
        "llm_ms": None,
        "planning_total_ms": None,
    }

    message_id: int | None = None
    if data.prompt:
        prompt_msg = Message(content=data.prompt.strip())
        db.add(prompt_msg)
        db.commit()
        db.refresh(prompt_msg)
        message_id = prompt_msg.id
    elif data.message_id is not None:
        existing_msg = db.get(Message, data.message_id)
        if existing_msg is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Message not found",
            )
        message_id = existing_msg.id

    if data.plan is not None:
        exec_plan = ExecutionPlan(
            steps=[
                PlanStep(
                    step_id=s.step_id,
                    script_id=s.script_id,
                    parameters=s.parameters,
                )
                for s in data.plan.steps
            ],
            cannot_handle_reason=data.plan.cannot_handle_reason,
        )
    else:
        try:
            exec_plan, plan_timings = create_execution_plan_with_metrics(data.prompt or "")
        except Exception as exc:
            total_ms = int((time.perf_counter() - t_command_start) * 1000)
            try:
                log_execution(
                    script_id=None,
                    parameters={"prompt": data.prompt or ""},
                    execution_status="failed",
                    summary=f"Failed: Planner unavailable — {exc}",
                    error_message=str(exc),
                    duration_ms=total_ms,
                    message_id=message_id,
                    timings={
                        **plan_timings,
                        "validation_ms": 0,
                        "execution_ms": 0,
                        "total_ms": total_ms,
                    },
                )
            except Exception:
                pass
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Planner unavailable: {exc}",
            )

    report = execute_plan(
        exec_plan,
        confirm_destructive=not data.confirm,
        message_id=message_id,
        interactive=False,
    )

    exec_timings = report.get("timings_ms", {})
    total_ms = int((time.perf_counter() - t_command_start) * 1000)
    timings = {
        **plan_timings,
        "validation_ms": exec_timings.get("validation_ms", 0),
        "execution_ms": exec_timings.get("execution_ms", 0),
        "total_ms": total_ms,
    }
    try:
        update_execution_timings(report.get("log_ids", []), timings)
    except Exception as exc:
        logger.warning("Failed to persist stage timings: %s", exc)
    logger.info("Command completed timings_ms=%s", timings)

    plan_response = AgentPlanResponse(
        steps=[
            AgentPlanStepSchema(
                step_id=s.step_id,
                script_id=s.script_id,
                parameters=s.parameters,
            )
            for s in exec_plan.steps
        ],
        cannot_handle_reason=exec_plan.cannot_handle_reason,
    )

    remaining_plan_data = report.get("remaining_plan")
    remaining_plan_response = (
        AgentPlanResponse(
            steps=[
                AgentPlanStepSchema(
                    step_id=s["step_id"],
                    script_id=s["script_id"],
                    parameters=s["parameters"],
                )
                for s in remaining_plan_data["steps"]
            ],
            cannot_handle_reason=remaining_plan_data.get("cannot_handle_reason", ""),
        )
        if remaining_plan_data is not None
        else None
    )

    return AgentExecuteResponse(
        message_id=message_id,
        log_ids=report.get("log_ids", []),
        plan=plan_response,
        completed=report["completed"],
        failed=report["failed"],
        skipped=report["skipped"],
        overall_success=report["overall_success"],
        confirmation_required=report.get("confirmation_required", False),
        remaining_plan=remaining_plan_response,
        message=report.get("message"),
        timings_ms=StageTimingsSchema(**timings),
    )
