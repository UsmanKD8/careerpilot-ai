"""POST /api/analyze: skills + resume quality score + ranked jobs (the main frontend contract)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.routes.workspace import load as load_workspace
from app.database import get_db
from app.models import AnalysisResult, Resume
from app.repositories import get_or_404, resume_text
from app.schemas import AnalyzeIn
from app.services.job_matcher import score_custom
from app.services.job_filters import matches_job
from app.services.resume_analyzer import analyze

router = APIRouter(prefix="/api", tags=["Analysis"])


@router.post("/analyze", summary="Analyze resume text")
def analyze_resume(body: AnalyzeIn, db: Session = Depends(get_db)):
    """Send `text` for a one-off analysis (nothing stored). Send `resume_id` to analyze a saved
    resume; only then is the result added to the analysis history.

    `custom` jobs (typed by the user) are scored with the same formula and merged into `jobs`.
    Bookmarked and tracked jobs from the workspace, and `include_ids`, are always returned, even
    when they are outside the top N, so the frontend can keep showing them."""
    text = resume_text(db, body)
    workspace = load_workspace(db)
    pinned = [*body.include_ids, *workspace["saved"], *workspace["records"]]
    filters = body.filters.model_dump(exclude_none=True) if body.filters else None
    report = analyze(text, body.top_n, body.method, pinned, filters=filters)
    # Retain saved/custom roles outside the current search, but do not let them
    # masquerade as recommendations. Custom jobs are scored and listed separately.
    extra = score_custom(text, report["skills"], body.custom, body.method)
    for job in extra:
        job["matches_filters"] = matches_job(job, filters)
        job["is_recommendation"] = job["matches_filters"]
    report["candidate_custom_jobs"] = sum(job["matches_filters"] for job in extra)
    # Merge custom and pinned jobs into the list, best match first
    if extra or len(report["jobs"]) > body.top_n:
        report["jobs"] = sorted([*extra, *report["jobs"]], key=lambda job: -job["match_pct"])
    # Save the result to history only when a saved resume was analyzed
    if body.resume_id is not None and not (body.text and body.text.strip()):
        get_or_404(db, Resume, body.resume_id, "Resume")
        top = next((j for j in report["jobs"] if j["is_recommendation"]), {})
        db.add(AnalysisResult(resume_id=body.resume_id, score=report["score"], breakdown=report["breakdown"],
                              skills=report["skills"], top_job_id=top.get("id"), top_job_title=top.get("title"),
                              top_match_pct=top.get("match_pct"), method=report["method_used"]))
        db.commit()
        report["saved_to_history"] = True
    return report
