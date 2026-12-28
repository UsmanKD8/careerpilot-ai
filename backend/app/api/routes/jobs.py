"""Job browsing: list, search, filters, categories, locations, details, similar jobs."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import String, func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Job
from app.repositories import apply_sort, paginate, to_dict
from app.schemas import JobSearchIn
from app.services.job_matcher import get_index, similar_jobs
from app.services.job_filters import dataset_mask, facets as filter_facets, posting_country
from app.utils.exceptions import not_found

router = APIRouter(prefix="/api/jobs", tags=["Jobs"])
SORTABLE = ("title", "company", "location", "category", "salary_min", "salary_max", "experience_level")


# Convert a job to a short JSON summary
def _summary(job):
    data = to_dict(job)
    data["country"] = posting_country(job.location)
    data["description"] = job.description[:300] + ("..." if len(job.description) > 300 else "")
    return data


# Build the job search query from the filters
def _search(db, f: JobSearchIn):
    stmt = select(Job)
    # Apply the country and title filters
    if f.country or f.title:
        # Use the same location/title semantics as recommendation ranking so the
        # two public browsing endpoints cannot silently disagree.
        index = get_index()
        mask = dataset_mask(index, {"country": f.country, "title": f.title})
        # No job matches, so return an empty result
        if not mask.any():
            stmt = stmt.where(False)
        # Some jobs match, so filter by their ids
        elif not mask.all():
            # Prefer the smaller list to keep SQLite bind counts low.
            if mask.sum() <= (~mask).sum():
                stmt = stmt.where(Job.id.in_(index.frame.id[mask].tolist()))
            else:
                stmt = stmt.where(Job.id.not_in(index.frame.id[~mask].tolist()))
    # Search the text in title and description
    if f.q:
        stmt = stmt.where(Job.title.ilike(f"%{f.q}%") | Job.description.ilike(f"%{f.q}%"))
    for column, value in ((Job.category, f.category), (Job.experience_level, f.experience_level),
                          (Job.employment_type, f.employment_type)):
        # Apply this filter only if it has a value
        if value:
            stmt = stmt.where(func.lower(column) == value.lower())
    # Filter by location
    if f.location:
        stmt = stmt.where(Job.location.ilike(f"%{f.location}%"))
    # Filter by remote or non-remote
    if f.remote is not None:
        stmt = stmt.where(Job.remote.is_(f.remote))
    # Filter by required skill
    if f.skill:
        stmt = stmt.where(Job.skills.cast(String).ilike(f'%"{f.skill}"%'))
    return paginate(db, apply_sort(stmt, Job, f.sort, SORTABLE), f.page, f.page_size, _summary)


# List jobs with pagination, filters and sorting
@router.get("", summary="List jobs with pagination, filters and sorting")
def list_jobs(q: str | None = None, category: str | None = None, location: str | None = None,
              country: str | None = None, title: str | None = None,
              experience_level: str | None = None, employment_type: str | None = None,
              remote: bool | None = None, skill: str | None = None, sort: str = "title",
              page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    return _search(db, JobSearchIn(q=q, category=category, location=location, country=country, title=title,
                                   experience_level=experience_level,
                                   employment_type=employment_type, remote=remote, skill=skill, sort=sort,
                                   page=page, page_size=page_size))


# Static paths are registered before /{job_id} so "categories" is never read as a job id.
@router.get("/facets", summary="Search filter values and known coverage from the local job catalog")
def facets():
    return filter_facets(get_index())


# List job categories with their counts
@router.get("/categories", summary="Job categories with counts")
def categories(db: Session = Depends(get_db)):
    rows = db.execute(select(Job.category, func.count()).group_by(Job.category).order_by(func.count().desc())).all()
    return {"categories": [{"category": c, "count": n} for c, n in rows]}


# List the most common job locations
@router.get("/locations", summary="Most common job locations")
def locations(limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.execute(select(Job.location, func.count()).where(Job.location.is_not(None))
                      .group_by(Job.location).order_by(func.count().desc()).limit(limit)).all()
    return {"locations": [{"location": l, "count": n} for l, n in rows]}


# Search jobs using filters sent as JSON
@router.post("/search", summary="Search jobs (same filters as GET /api/jobs, in a JSON body)")
def search(body: JobSearchIn, db: Session = Depends(get_db)):
    return _search(db, body)


# Return one job with its full description
@router.get("/{job_id}", summary="One job with its full description")
def get_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(Job, job_id)
    # Stop if the job does not exist
    if job is None:
        raise not_found("Job")
    return dict(to_dict(job), country=posting_country(job.location))


# Return jobs similar to the selected job
@router.get("/{job_id}/similar", summary="Similar jobs and the job's cluster (alternative career paths)")
def similar(job_id: str, top_n: int = Query(10, ge=1, le=50)):
    return similar_jobs(job_id, top_n)
