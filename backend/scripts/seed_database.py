"""Create the database schema (Alembic) and load jobs + skills into SQLite.

    python scripts/seed_database.py           # only reloads when the dataset changed
    python scripts/seed_database.py --force
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sqlalchemy import func, select  # noqa: E402

from app.database import SessionLocal, init_db  # noqa: E402
from app.models import Job, Skill  # noqa: E402
from app.repositories import ensure_user, seed_reference_data  # noqa: E402
from app.services.job_matcher import get_index  # noqa: E402

if __name__ == "__main__":
    init_db()
    with SessionLocal() as db:
        ensure_user(db)
        changed = seed_reference_data(db, get_index(), force="--force" in sys.argv)
        print(f"{'Seeded' if changed else 'Already up to date'}: "
              f"{db.scalar(select(func.count(Job.id)))} jobs, {db.scalar(select(func.count(Skill.id)))} skills")
