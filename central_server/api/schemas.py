"""Pydantic request and response schemas for conversation and agent endpoints."""

from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ConversationCreate(BaseModel):
    """Payload to start a new conversation."""

    title: str = Field(
        default="New Conversation",
        min_length=1,
        max_length=255,
    )


class ConversationResponse(BaseModel):
    """Serialized conversation returned by API responses."""

    id: int
    title: str
    created_at: datetime

    # Allow Pydantic to read fields directly from SQLAlchemy ORM instances
    model_config = ConfigDict(from_attributes=True)


class VerifyRequest(BaseModel):
    """Payload to verify the owner's personal passcode."""

    passcode: str = Field(min_length=1, max_length=200)


class MessageCreate(BaseModel):
    """Payload to add a new message to a conversation."""

    content: str = Field(min_length=1, max_length=10000)


class MessageResponse(BaseModel):
    """Serialized message returned by API responses."""

    id: int
    conversation_id: int
    role: str
    content: str
    created_at: datetime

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
    conversation_id: int | None = None

    @model_validator(mode="after")
    def check_prompt_or_plan(self) -> "AgentExecuteRequest":
        """Require at least one of prompt or plan."""
        if not self.prompt and self.plan is None:
            raise ValueError("Provide either 'prompt' or 'plan'.")
        return self


class AgentExecuteResponse(BaseModel):
    """Completion report returned after plan validation and execution."""

    plan: AgentPlanResponse
    completed: list[dict[str, Any]]
    failed: list[dict[str, Any]]
    skipped: list[dict[str, Any]]
    overall_success: bool
    confirmation_required: bool = False
    message: str | None = None
