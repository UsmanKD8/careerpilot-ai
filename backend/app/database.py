"""SQLite + SQLAlchemy setup. The schema is created by Alembic migrations (init_db)."""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import BASE_DIR, settings

engine = create_engine(settings.database_url, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


# Turn on foreign key checks for every SQLite connection
@event.listens_for(engine, "connect")
def _enable_foreign_keys(connection, _):
    connection.execute("PRAGMA foreign_keys=ON")


# Base class for all database tables
class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency: one session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Bring the database to the latest schema (same as: alembic upgrade head)."""
    from alembic import command
    from alembic.config import Config
    config = Config(str(BASE_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BASE_DIR / "migrations"))
    command.upgrade(config, "head")
