"""Protected API routes for inspecting capabilities, logs, planning, and execution."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from central_server.api.dependencies import verify_owner
from central_server.api.schemas import (
    AgentExecuteRequest,
    AgentExecuteResponse,
    AgentPlanRequest,
    AgentPlanResponse,
    AgentPlanStepSchema,
)
from central_server.database.connection import get_db
from central_server.database.models import Conversation
from central_server.database.registry_service import (
    get_enabled_capabilities,
    get_recent_executions,
)
from local_agent.executor import ExecutionPlan, PlanStep, execute_plan
from local_agent.planner import create_execution_plan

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
    """Validate and execute either a supplied plan or one generated from prompt."""
    if data.conversation_id is not None:
        conversation = db.get(Conversation, data.conversation_id)
        if conversation is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found",
            )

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
            exec_plan = create_execution_plan(data.prompt or "")
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Planner unavailable: {exc}",
            )

    report = execute_plan(
        exec_plan,
        confirm_destructive=not data.confirm,
        conversation_id=data.conversation_id,
        interactive=False,
    )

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

    return AgentExecuteResponse(
        plan=plan_response,
        completed=report["completed"],
        failed=report["failed"],
        skipped=report["skipped"],
        overall_success=report["overall_success"],
        confirmation_required=report.get("confirmation_required", False),
        message=report.get("message"),
    )
