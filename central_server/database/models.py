
"""SQLAlchemy ORM models for Cypher / Mini JARVIS PostgreSQL tables."""

from datetime import datetime

from sqlalchemy import (
    String,
    Text,
    Integer,
    DateTime,
    ForeignKey,
    Boolean,
    JSON,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from central_server.database.connection import Base


# 1. CONVERSATIONS TABLE
class Conversation(Base):
    """A chat/task session stored for Cypher."""

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(255), default="New Conversation")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    messages = relationship(
        "Message", back_populates="conversation", cascade="all, delete-orphan"
    )


# 3. MESSAGES TABLE
class Message(Base):
    """Individual user or assistant messages belonging to a conversation."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)

    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    conversation = relationship("Conversation", back_populates="messages")


# 4. DEVICES TABLE
class Device(Base):
    """Desktop/client devices registered for local execution."""

    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)

    device_name: Mapped[str] = mapped_column(String(100), nullable=False)
    device_type: Mapped[str] = mapped_column(String(50), default="desktop")

    # Store a hash of the device token, never the raw token.
    token_hash: Mapped[str | None] = mapped_column(
        String(255), unique=True, nullable=True
    )

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


# 5. CATEGORIES TABLE
class Category(Base):
    """Logical groupings for registered Cypher capabilities (e.g., Browser, Files)."""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    scripts = relationship("Script", back_populates="category")


# 6. SCRIPTS TABLE (Capability Registry)
class Script(Base):
    """Metadata registry of pre-written Python tasks Cypher can plan and run."""

    __tablename__ = "scripts"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    script_name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    module_path: Mapped[str] = mapped_column(String(255), nullable=False)
    function_name: Mapped[str] = mapped_column(String(100), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    category = relationship("Category", back_populates="scripts")
    parameters = relationship(
        "Parameter", back_populates="script", cascade="all, delete-orphan"
    )
    permission = relationship(
        "Permission",
        back_populates="script",
        uselist=False,
        cascade="all, delete-orphan",
    )
    execution_logs = relationship("ExecutionLog", back_populates="script")


# 7. PARAMETERS TABLE
class Parameter(Base):
    """Argument definitions (type, required flag, default) for each Script."""

    __tablename__ = "parameters"
    __table_args__ = (
        UniqueConstraint("script_id", "parameter_name", name="uq_script_parameter"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    script_id: Mapped[str] = mapped_column(
        ForeignKey("scripts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parameter_name: Mapped[str] = mapped_column(String(100), nullable=False)
    data_type: Mapped[str] = mapped_column(String(50), nullable=False)
    is_required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    default_value: Mapped[str | None] = mapped_column(String(255), nullable=True)

    script = relationship("Script", back_populates="parameters")


# 8. PERMISSIONS TABLE
class Permission(Base):
    """Execution policy controlling whether a script is allowed or needs confirmation."""

    __tablename__ = "permissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    script_id: Mapped[str] = mapped_column(
        ForeignKey("scripts.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    is_allowed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    requires_confirmation: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    risk_level: Mapped[str] = mapped_column(String(20), default="low", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    script = relationship("Script", back_populates="permission")


# 9. EXECUTION LOGS TABLE
class ExecutionLog(Base):
    """Audit log recording every planned script execution, parameters, status, and timing."""

    __tablename__ = "execution_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    script_id: Mapped[str] = mapped_column(
        ForeignKey("scripts.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    conversation_id: Mapped[int | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True, index=True
    )

    parameters: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    execution_status: Mapped[str] = mapped_column(String(30), nullable=False)
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    script = relationship("Script", back_populates="execution_logs")
