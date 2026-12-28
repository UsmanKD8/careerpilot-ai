"""AI writing assistant endpoints. Every answer says whether Gemini or the local template wrote it."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CoverLetter, Job
from app.repositories import USER_ID, resume_text
from app.schemas import BulletsIn, CoverLetterIn, CVDraftIn, SummaryIn, TailorIn
from app.services import cover_letter as writer
from app.services.cv_draft import draft_cv
from app.utils.exceptions import AppError, not_found

router = APIRouter(prefix="/api/ai", tags=["AI Writing"])


def _job(db, body):
    """Job title / description from the request, or from the selected job in the database."""
    # Use a job from the dataset when its id is given
    if body.job_id:
        job = db.get(Job, body.job_id)
        # Stop if the job does not exist
        if job is None:
            raise not_found("Job")
        return job.title, job.description, getattr(body, "company", None) or job.company, job.skills
    # Without a job id, a job title is required
    if not body.job_title:
        raise AppError("Provide a job_id or a job_title.", "MISSING_JOB")
    return body.job_title, body.job_description or "", getattr(body, "company", None), None


# Write a CV draft from short notes using Gemini
@router.post("/draft-cv", summary="Editable CV draft from short notes (Gemini, needs consent)")
def cv_draft(body: CVDraftIn):
    return draft_cv(body.notes, body.consent_external_ai)


# Write a professional summary from the resume
@router.post("/summary", summary="Professional summary from the resume's own facts")
def summary(body: SummaryIn, db: Session = Depends(get_db)):
    return writer.summary(resume_text(db, body), body.target_role, body.consent_external_ai)


# Write a cover letter for the selected job
@router.post("/cover-letter", summary="Personalized cover letter for a job")
def cover_letter(body: CoverLetterIn, db: Session = Depends(get_db)):
    title, description, company, _ = _job(db, body)
    result = writer.cover_letter(resume_text(db, body), title, description, company, body.tone, body.consent_external_ai)
    # Save the letter only if the user asked for it
    if body.save:
        letter = CoverLetter(user_id=USER_ID, job_id=body.job_id, job_title=title, content=result["text"],
                             generated_by=result["generated_by"])
        db.add(letter)
        db.commit()
        result["id"] = letter.id
    return result


# Improve the wording of resume bullet points
@router.post("/improve-bullets", summary="Improve experience bullet points (grammar, action verbs, tone)")
def improve_bullets(body: BulletsIn):
    return writer.improve_bullets(body.bullets, body.tone, body.consent_external_ai)


# Suggest how to adjust the resume for a job
@router.post("/tailor-resume", summary="Suggestions to tailor the resume to a selected job")
def tailor(body: TailorIn, db: Session = Depends(get_db)):
    title, description, _, skills = _job(db, body)
    return writer.tailor_resume(resume_text(db, body), title, description, skills, body.consent_external_ai)
