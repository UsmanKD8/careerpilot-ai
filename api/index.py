"""Public entry point. Nothing a visitor sends is ever stored on the server: every request uses a
database session that is rolled back, and the workspace lives in the visitor's own browser
(public/public-workspace.js)."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent / "backend"
DB = Path(tempfile.gettempdir()) / f"careerpilot_{os.getpid()}.db"   # deployed files are read-only
shutil.copyfile(BACKEND / "careerpilot.db", DB)
os.environ["DATABASE_URL"] = f"sqlite:///{DB.as_posix()}"
os.environ.setdefault("GEMINI_MODEL", "gemini-3.5-flash-lite")
# Public employer job boards (no key needed), chosen because they hire in Pakistan or remotely worldwide.
os.environ.setdefault("CAREERPILOT_GREENHOUSE_BOARDS", "gomotive,careem,binance,canonical")
os.environ.setdefault("CAREERPILOT_LEVER_SITES", "educative,binance")
os.environ.setdefault("CAREERPILOT_SMARTRECRUITERS_COMPANIES", "Devsinc,DeliveryHero")
os.environ.setdefault("CAREERPILOT_ATS_MAX_BOARDS", "6")
os.environ.setdefault("CAREERPILOT_ATS_MAX_PER_BOARD", "400")
os.environ.setdefault("CAREERPILOT_ATS_MAX_DETAILS", "30")
sys.path.insert(0, str(BACKEND))

from fastapi import Depends  # noqa: E402

from app.api.routes.workspace import workspace_jobs  # noqa: E402
from app.database import SessionLocal, get_db, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AppMeta  # noqa: E402
from app.repositories import ensure_user, seed_reference_data  # noqa: E402
from app.schemas import WorkspaceIn  # noqa: E402
from app.services.job_matcher import get_index  # noqa: E402

init_db()
with SessionLocal() as _db:
    ensure_user(_db)
    seed_reference_data(_db, get_index())


# Give each request a database session that is rolled back, so nothing is saved
def visitor_db():
    db = SessionLocal()
    db.commit = db.flush      # ids still work, but nothing is kept
    try:
        yield db
    finally:
        db.rollback()
        db.close()


app.dependency_overrides[get_db] = visitor_db


# Return details of the jobs kept in the visitor's browser
@app.post("/api/workspace/jobs", tags=["Workspace"], summary="Job metadata for the browser-held workspace")
def browser_workspace_jobs(body: WorkspaceIn, db=Depends(visitor_db)):
    db.merge(AppMeta(key="workspace", value=body.model_dump_json(exclude_none=True)))
    return workspace_jobs(db)


# When the built frontend is served from "/" (local run), API routes must come before it.
app.router.routes.insert(0, app.router.routes.pop())
