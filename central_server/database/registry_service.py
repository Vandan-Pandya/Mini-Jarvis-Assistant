"""Scoped database access helper for Cypher's capability registry and logs.

Exposes narrow, parameterized queries so neither the LLM nor arbitrary code
touches PostgreSQL directly. Later, the MCP server can wrap these exact functions.
"""

from typing import Any
from sqlalchemy import select, update
from sqlalchemy.orm import joinedload

from central_server.database.connection import SessionLocal
from central_server.database.models import ExecutionLog, Message, Permission, Script


def get_enabled_capabilities() -> list[dict[str, Any]]:
    """Return summarized metadata for all enabled and permitted scripts."""
    with SessionLocal() as db:
        statement = (
            select(Script)
            .options(
                joinedload(Script.category),
                joinedload(Script.parameters),
                joinedload(Script.permission),
            )
            .where(Script.is_enabled.is_(True))
            .order_by(Script.id.asc())
        )
        scripts = db.scalars(statement).unique().all()

        capabilities: list[dict[str, Any]] = []
        for script in scripts:
            if script.permission and not script.permission.is_allowed:
                continue
            capabilities.append(
                {
                    "script_id": script.id,
                    "script_name": script.script_name,
                    "category": script.category.name if script.category else None,
                    "description": script.description,
                    "parameters": {
                        p.parameter_name: f"{p.data_type} — {p.description}"
                        for p in script.parameters
                    },
                    "required": [
                        p.parameter_name for p in script.parameters if p.is_required
                    ],
                }
            )
        return capabilities


def get_script_policy(script_id: str) -> dict[str, Any] | None:
    """Return enabled/permission policy for a script, or None if not registered."""
    with SessionLocal() as db:
        script = db.scalar(
            select(Script)
            .options(joinedload(Script.permission))
            .where(Script.id == script_id)
        )
        if script is None:
            return None

        perm = script.permission
        return {
            "script_id": script.id,
            "is_enabled": script.is_enabled,
            "is_allowed": perm.is_allowed if perm else True,
            "requires_confirmation": perm.requires_confirmation if perm else False,
            "risk_level": perm.risk_level if perm else "low",
        }


def save_message(content: str) -> dict[str, Any]:
    """Persist a user prompt/task message and return its serialized fields."""
    with SessionLocal() as db:
        entry = Message(content=content.strip())
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return {
            "id": entry.id,
            "content": entry.content,
            "created_at": entry.created_at,
        }


def get_messages(limit: int = 50) -> list[dict[str, Any]]:
    """Return stored user prompts/messages, newest first."""
    with SessionLocal() as db:
        statement = (
            select(Message)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        )
        rows = db.scalars(statement).all()
        return [
            {
                "id": r.id,
                "content": r.content,
                "created_at": r.created_at,
            }
            for r in rows
        ]


def log_execution(
    script_id: str | None,
    parameters: dict[str, Any],
    execution_status: str,
    summary: str | None = None,
    result: str | None = None,
    error_message: str | None = None,
    duration_ms: int | None = None,
    message_id: int | None = None,
    timings: dict[str, Any] | None = None,
) -> int:
    """Persist one execution log entry and return its ID."""
    with SessionLocal() as db:
        entry = ExecutionLog(
            script_id=script_id,
            message_id=message_id,
            parameters=parameters,
            execution_status=execution_status,
            summary=summary,
            result=result,
            error_message=error_message,
            duration_ms=duration_ms,
            timings=timings,
        )
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return entry.id


def update_execution_timings(log_ids: list[int], timings: dict[str, Any]) -> None:
    """Attach finalized stage/end-to-end timings to the execution log rows for one command."""
    if not log_ids:
        return
    with SessionLocal() as db:
        db.execute(
            update(ExecutionLog)
            .where(ExecutionLog.id.in_(log_ids))
            .values(timings=timings)
        )
        db.commit()


def get_recent_executions(limit: int = 10) -> list[dict[str, Any]]:
    """Return the most recent execution log entries."""
    with SessionLocal() as db:
        statement = (
            select(ExecutionLog)
            .order_by(ExecutionLog.executed_at.desc(), ExecutionLog.id.desc())
            .limit(limit)
        )
        rows = db.scalars(statement).all()
        return [
            {
                "id": r.id,
                "script_id": r.script_id,
                "message_id": r.message_id,
                "parameters": r.parameters,
                "execution_status": r.execution_status,
                "summary": r.summary,
                "result": r.result,
                "error_message": r.error_message,
                "duration_ms": r.duration_ms,
                "timings": r.timings,
                "executed_at": r.executed_at.isoformat() if r.executed_at else None,
            }
            for r in rows
        ]
