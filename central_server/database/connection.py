"""PostgreSQL database engine, session factory, and FastAPI DB dependency."""

import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

# Load DATABASE_URL from .env
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is missing from .env")

# pool_pre_ping checks connections before reuse so stale DB connections recover cleanly
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)

# Factory for creating per-request database sessions
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False
)


class Base(DeclarativeBase):
    """Base class inherited by all SQLAlchemy ORM models."""

    pass


def get_db():
    """Yield a database session for a FastAPI request and close it afterward."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
