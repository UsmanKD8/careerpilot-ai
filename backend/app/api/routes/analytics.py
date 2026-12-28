"""Dashboard analytics."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.services import analytics

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


# Return the counts shown on the dashboard cards
@router.get("/dashboard", summary="Counts for the dashboard cards")
def dashboard(db: Session = Depends(get_db)):
    return analytics.dashboard(db)


# Compare skill demand in jobs with the latest saved resume
@router.get("/skills", summary="Skill demand in the job dataset vs the latest saved resume")
def skills(category: str | None = None, top: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    return analytics.skills(db, category, top)


# Return application tracker statistics
@router.get("/applications", summary="Application tracker statistics")
def applications(db: Session = Depends(get_db)):
    return analytics.applications(db)


# Return the past resume scores
@router.get("/history", summary="Resume score history")
def history(limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)):
    return analytics.history(db, limit)
