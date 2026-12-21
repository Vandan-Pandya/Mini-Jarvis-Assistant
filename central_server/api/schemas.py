"""Pydantic request and response schemas for conversation and agent endpoints."""

from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, model_validator


class VerifyRequest(BaseModel):
    """Payload to verify the owner's personal passcode."""

    passcode: str = Field(min_length=1, max_length=200)


class MessageCreate(BaseModel):
    """Payload to store a user prompt/task sent to Cypher."""

    content: str = Field(min_length=1, max_length=10000)


class MessageResponse(BaseModel):
    """Serialized prompt message returned by API responses."""

    id: int
    content: str
    created_at: datetime

    # Allow Pydantic to read fields directly from SQLAlchemy ORM instances
    model_config = ConfigDict(from_attributes=True)


class AgentPlanStepSchema(BaseModel):
    """Single step inside an execution plan."""

    step_id: int
    script_id: str
    parameters: dict[str, Any] = {}


class AgentPlanRequest(BaseModel):
    """Prompt payload sent to the LLM planner."""

    prompt: str = Field(min_length=1, max_length=2000)


class AgentPlanResponse(BaseModel):
    """Structured execution plan returned by the planner."""

    steps: list[AgentPlanStepSchema]
    cannot_handle_reason: str = ""


class AgentExecuteRequest(BaseModel):
    """Payload to plan & execute a prompt, or execute a pre-built plan directly."""

    prompt: str | None = Field(default=None, min_length=1, max_length=2000)
    plan: AgentPlanResponse | None = None
    confirm: bool = False
    message_id: int | None = None

    @model_validator(mode="after")
    def check_prompt_or_plan(self) -> "AgentExecuteRequest":
        """Require at least one of prompt or plan."""
        if not self.prompt and self.plan is None:
            raise ValueError("Provide either 'prompt' or 'plan'.")
        return self


class StageTimingsSchema(BaseModel):
    """Pipeline stage and end-to-end command latency metrics in milliseconds."""

    db_retrieval_ms: int | None = None
    prompt_build_ms: int | None = None
    llm_ms: int | None = None
    planning_total_ms: int | None = None
    validation_ms: int = 0
    execution_ms: int = 0
    total_ms: int


class AgentExecuteResponse(BaseModel):
    """Completion report returned after plan validation and execution."""

    message_id: int | None = None
    log_ids: list[int] = []
    plan: AgentPlanResponse
    completed: list[dict[str, Any]]
    failed: list[dict[str, Any]]
    skipped: list[dict[str, Any]]
    overall_success: bool
    confirmation_required: bool = False
    remaining_plan: AgentPlanResponse | None = None
    message: str | None = None
    timings_ms: StageTimingsSchema | None = None
