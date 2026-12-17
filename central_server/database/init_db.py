"""Standalone helper script to create all SQLAlchemy tables in PostgreSQL."""

from central_server.database.connection import engine, Base
from central_server.database import models  # noqa: F401 — registers all ORM models on Base


def create_tables():
    """Create any missing tables defined in models.py."""
    Base.metadata.create_all(bind=engine)
    print("Mini JARVIS database tables created successfully!")


if __name__ == "__main__":
    create_tables()
