"""Saved jobs (bookmarks) and the application tracker."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Application, ApplicationStatusHistory, Job, SavedJob
from app.repositories import USER_ID, apply_sort, get_or_404, paginate, to_dict
from app.schemas import ApplicationIn, ApplicationPatch, SavedJobIn
from app.utils.exceptions import AppError, not_found

router = APIRouter(prefix="/api", tags=["Saved jobs & applications"])


def _saved(row):
    job = row.job
    return {**to_dict(row), "job": None if job is None else to_dict(job, exclude=("description",))}


@router.get("/saved-jobs")
def list_saved(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    stmt = select(SavedJob).where(SavedJob.user_id == USER_ID).order_by(SavedJob.created_at.desc())
    return paginate(db, stmt, page, page_size, _saved)


@router.post("/saved-jobs", status_code=201)
def save_job(body: SavedJobIn, db: Session = Depends(get_db)):
    job = db.get(Job, body.job_id)
    if job is None:
        raise not_found("Job")
    if db.scalar(select(SavedJob).where(SavedJob.user_id == USER_ID, SavedJob.job_id == body.job_id)):
        raise AppError("This job is already saved.", "ALREADY_SAVED", 409)
    row = SavedJob(user_id=USER_ID, job_id=job.id, job_title=job.title, note=body.note)
    db.add(row)
    db.commit()
    return _saved(row)


@router.delete("/saved-jobs/{saved_id}")
def delete_saved(saved_id: int, db: Session = Depends(get_db)):
    db.delete(get_or_404(db, SavedJob, saved_id, "Saved job"))
    db.commit()
    return {"deleted": True, "id": saved_id}


def _application(row):
    return {**to_dict(row), "history": [to_dict(h, exclude=("application_id",)) for h in row.history]}


@router.get("/applications")
def list_applications(status: str | None = None, q: str | None = None, sort: str = "-updated_at",
                      page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                      db: Session = Depends(get_db)):
    stmt = select(Application).where(Application.user_id == USER_ID)
    if status:
        stmt = stmt.where(Application.status.ilike(status))
    if q:
        stmt = stmt.where(Application.job_title.ilike(f"%{q}%") | Application.company.ilike(f"%{q}%"))
    stmt = apply_sort(stmt, Application, sort, ("job_title", "company", "status", "created_at", "updated_at"))
    return paginate(db, stmt, page, page_size, _application)


@router.post("/applications", status_code=201)
def create_application(body: ApplicationIn, db: Session = Depends(get_db)):
    job = db.get(Job, body.job_id) if body.job_id else None
    if body.job_id and job is None:
        raise not_found("Job")
    title = body.job_title or (job.title if job else None)
    if not title:
        raise AppError("Provide a job_id or a job_title.", "MISSING_JOB")
    row = Application(user_id=USER_ID, job_id=body.job_id, job_title=title, status=body.status, notes=body.notes,
                      company=body.company or (job.company if job else None))
    row.history.append(ApplicationStatusHistory(status=body.status, note="Created"))
    db.add(row)
    db.commit()
    return _application(row)


@router.patch("/applications/{application_id}", summary="Change status or notes (status changes are logged)")
def update_application(application_id: int, body: ApplicationPatch, db: Session = Depends(get_db)):
    row = get_or_404(db, Application, application_id, "Application")
    if body.notes is not None:
        row.notes = body.notes
    if body.status and body.status != row.status:
        row.status = body.status
        row.history.append(ApplicationStatusHistory(status=body.status, note=body.note))
    db.commit()
    return _application(row)


@router.delete("/applications/{application_id}")
def delete_application(application_id: int, db: Session = Depends(get_db)):
    db.delete(get_or_404(db, Application, application_id, "Application"))
    db.commit()
    return {"deleted": True, "id": application_id}
