"""Numbers for the dashboard. Everything is computed from the database and the live index."""
from collections import Counter

import numpy as np
from sqlalchemy import func, select

from app.models import (APPLICATION_STATUSES, AnalysisResult, Application, ApplicationStatusHistory, Job,
                        LearningMilestone, LearningRoadmap, Resume, SavedJob)
from app.repositories import USER_ID, to_dict
from app.services.job_matcher import get_index
from app.services.skill_extractor import get_extractor


# Count the rows that match a condition
def _count(db, model, *where):
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0


# Get the most recently updated resume
def _latest_resume(db):
    return db.scalar(select(Resume).where(Resume.user_id == USER_ID).order_by(Resume.updated_at.desc()))


# Collect the numbers for the dashboard
def dashboard(db):
    latest = db.scalar(select(AnalysisResult).join(Resume).where(Resume.user_id == USER_ID)
                       .order_by(AnalysisResult.created_at.desc()))
    total = _count(db, LearningMilestone)
    done = _count(db, LearningMilestone, LearningMilestone.completed.is_(True))
    index = get_index()
    return {"resumes": _count(db, Resume, Resume.user_id == USER_ID),
            "saved_jobs": _count(db, SavedJob, SavedJob.user_id == USER_ID),
            "applications": _count(db, Application, Application.user_id == USER_ID),
            "applications_by_status": applications(db)["by_status"],
            "roadmaps": _count(db, LearningRoadmap, LearningRoadmap.user_id == USER_ID),
            "milestones": {"completed": done, "total": total, "percent": round(100 * done / total, 1) if total else 0.0},
            "latest_analysis": to_dict(latest, exclude=("breakdown",)) if latest else None,
            "dataset": {"jobs": len(index.frame), "categories": int(index.frame.category.nunique()),
                        "clusters": len(index.clusters), "skills_tracked": len(index.skill_names)}}


def skills(db, category=None, top=20):
    """Market demand per skill (share of postings that require it) and how the saved resume compares."""
    index = get_index()
    mask = np.ones(len(index.frame), dtype=bool)
    # Count only jobs of the selected category
    if category:
        mask = (index.frame.category.fillna("").str.lower() == category.lower()).to_numpy()
    jobs = int(mask.sum())
    counts = np.asarray(index.skill_matrix[mask].sum(axis=0)).ravel() if jobs else np.zeros(len(index.skill_names))
    resume = _latest_resume(db)
    have = set(get_extractor().names(resume.text)) if resume else set()
    demand = [{"skill": index.skill_names[i], "jobs": int(counts[i]), "share": round(float(counts[i]) / jobs, 4),
               "category": get_extractor().category.get(index.skill_names[i], "Other"),
               "in_resume": index.skill_names[i] in have if resume else None}
              for i in np.argsort(-counts)[:top] if counts[i] > 0]
    by_category = Counter(get_extractor().category.get(s, "Other") for s in have)
    return {"category": category, "jobs_considered": jobs, "top_demand": demand,
            "resume_id": resume.id if resume else None, "resume_skill_count": len(have),
            "resume_skills_by_category": dict(by_category.most_common()),
            "note": None if resume else "Save a resume to compare your skills with market demand."}


# Count applications by status
def applications(db):
    rows = dict(db.execute(select(Application.status, func.count()).where(Application.user_id == USER_ID)
                           .group_by(Application.status)).all())
    by_status = {status: rows.get(status, 0) for status in APPLICATION_STATUSES}
    submitted = sum(v for k, v in by_status.items() if k != "Saved")
    responded = by_status["Interview"] + by_status["Offered"] + by_status["Rejected"]
    timeline = db.execute(select(func.date(ApplicationStatusHistory.changed_at), ApplicationStatusHistory.status,
                                 func.count()).join(Application).where(Application.user_id == USER_ID)
                          .group_by(func.date(ApplicationStatusHistory.changed_at), ApplicationStatusHistory.status)
                          .order_by(func.date(ApplicationStatusHistory.changed_at))).all()
    return {"total": sum(by_status.values()), "by_status": by_status,
            "response_rate_pct": round(100 * responded / submitted, 1) if submitted else None,
            "timeline": [{"date": d, "status": s, "count": n} for d, s, n in timeline]}


def history(db, limit=50):
    """Resume score and best match over time (only analyses of saved resumes are recorded)."""
    rows = db.execute(select(AnalysisResult, Resume.title).join(Resume).where(Resume.user_id == USER_ID)
                      .order_by(AnalysisResult.created_at.desc()).limit(limit)).all()
    items = [{**to_dict(a, exclude=("breakdown", "skills")), "resume_title": title, "skill_count": len(a.skills)}
             for a, title in rows]
    return {"count": len(items), "items": items}
