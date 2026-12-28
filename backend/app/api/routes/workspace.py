"""GET/PUT /api/workspace: the React frontend's single-user state (bookmarks, application notes, custom jobs)."""
import json

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AppMeta, Job
from app.schemas import CustomRole, WorkspaceIn
from app.services.job_filters import custom_metadata, posting_country

router = APIRouter(prefix="/api/workspace", tags=["Workspace"])
EMPTY = {"saved": [], "records": {}, "custom": []}


# Load the saved workspace, or an empty one
def load(db):
    # ponytail: one JSON row, replaced whole on every save (what the frontend sends). It is not mirrored
    # into the saved_jobs / applications tables; do that if the analytics endpoints must count it.
    row = db.get(AppMeta, "workspace")
    return json.loads(row.value) if row else dict(EMPTY)


# Return the user's bookmarks, applications and custom jobs
@router.get("", summary="Load the frontend workspace")
def get_workspace(db: Session = Depends(get_db)):
    return load(db)


@router.get("/jobs", summary="Saved, tracked, and custom job metadata without a resume")
def workspace_jobs(db: Session = Depends(get_db)):
    """Restore the workspace even with no active resume. No score is computed."""
    workspace = load(db)
    custom = {role.id: role for raw in workspace["custom"] for role in [CustomRole.model_validate(raw)]}
    ids = list(dict.fromkeys([*workspace["saved"], *workspace["records"], *custom]))
    dataset_ids = [job_id for job_id in ids if job_id not in custom]
    found = {}
    # Chunk ids for compatibility with SQLite builds with lower bind limits.
    for i in range(0, len(dataset_ids), 400):
        for job in db.scalars(select(Job).where(Job.id.in_(dataset_ids[i:i + 400]))):
            found[job.id] = {
                "id": job.id, "title": job.title, "company": job.company, "location": job.location,
                "country": posting_country(job.location), "description": job.description,
                "required": list(job.skills or []), "remote": job.remote,
                "experience_level": job.experience_level, "employment_type": job.employment_type,
                "category": job.category, "cluster": job.cluster, "source": job.source,
            }
    for role in custom.values():
        found[role.id] = {
            "id": role.id, "title": role.title, "company": role.company or None,
            "location": role.location or None, "description": role.description,
            "required": list(dict.fromkeys(skill.strip() for skill in role.skills if skill.strip())),
            **custom_metadata(role), "cluster": None,
        }
    return {"jobs": [found[job_id] for job_id in ids if job_id in found],
            "missing_ids": [job_id for job_id in ids if job_id not in found]}


# Save the whole workspace
@router.put("", summary="Replace the frontend workspace")
def save_workspace(body: WorkspaceIn, db: Session = Depends(get_db)):
    db.merge(AppMeta(key="workspace", value=body.model_dump_json(exclude_none=True)))
    db.commit()
    return {"saved": True}
