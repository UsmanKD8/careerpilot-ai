"""Job recommendations, method comparison and the what-if simulator."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories import resume_text
from app.schemas import CompareIn, RecommendIn, SimulateIn
from app.services import job_matcher

router = APIRouter(prefix="/api/recommendations", tags=["Recommendations"])


# Return the best matching jobs for a resume
@router.post("", summary="Ranked job recommendations (tfidf | hybrid | semantic)")
def recommend(body: RecommendIn, db: Session = Depends(get_db)):
    filters = body.filters.model_dump(exclude_none=True) if body.filters else None
    return job_matcher.recommend(resume_text(db, body), body.method, body.top_n, filters=filters, skills=body.skills)


# Compare the three matching methods side by side
@router.post("/compare", summary="Run all three matching approaches side by side")
def compare(body: CompareIn, db: Session = Depends(get_db)):
    filters = body.filters.model_dump(exclude_none=True) if body.filters else None
    return job_matcher.compare_methods(resume_text(db, body), body.top_n, filters=filters)


# Show how the match changes if new skills are added
@router.post("/simulate", summary="What-if: recompute the match with hypothetical extra skills")
def simulate(body: SimulateIn, db: Session = Depends(get_db)):
    return job_matcher.simulate(resume_text(db, body), body.job_id, body.add_skills, body.method)
