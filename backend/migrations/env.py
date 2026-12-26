"""Alembic environment: uses the app's own database URL and models."""
from alembic import context
from sqlalchemy import create_engine

from app import models  # noqa: F401  (registers all tables on Base.metadata)
from app.config import settings
from app.database import Base

target_metadata = Base.metadata


def run_migrations():
    engine = create_engine(settings.database_url)
    with engine.connect() as connection:
        # render_as_batch: SQLite cannot ALTER most things, batch mode recreates the table
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
