"""Resume upload, parsing and saved resumes (with version history)."""
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Resume, ResumeVersion
from app.repositories import USER_ID, apply_sort, get_or_404, paginate, to_dict
from app.schemas import ParseIn, ResumeIn, ResumeUpdate
from app.services.resume_parser import extract_text, parse_resume, structured_to_text
from app.utils.exceptions import AppError
from app.utils.file_handler import read_limited
from app.utils.validators import safe_filename

router = APIRouter(prefix="/api", tags=["Resumes"])


@router.post("/extract", summary="Extract text from an uploaded PDF / DOCX / TXT (raw bytes body)")
async def extract(request: Request):
    """Body: raw file bytes. Header `X-Filename`: URL-encoded file name. Nothing is stored."""
    filename = safe_filename(request.headers.get("x-filename"))
    text = extract_text(filename, await read_limited(request))
    return {"text": text, "filename": filename, "characters": len(text)}


# Convert resume text into structured data
@router.post("/resumes/parse", summary="Parse resume text into structured JSON (not stored)")
def parse(body: ParseIn):
    return parse_resume(body.text)


# Get resume text from plain text or structured data
def _text_of(body):
    text = body.text or (structured_to_text(body.structured) if body.structured else None)
    # Stop if the resume is empty
    if not text or not text.strip():
        raise AppError("Provide resume text or structured resume data.", "EMPTY_TEXT")
    return text


# Save a new resume with its first version
@router.post("/resumes", status_code=201, summary="Save a resume (explicit user action)")
def create_resume(body: ResumeIn, db: Session = Depends(get_db)):
    text = _text_of(body)
    resume = Resume(user_id=USER_ID, title=body.title, text=text, structured=body.structured or parse_resume(text))
    resume.versions.append(ResumeVersion(version=1, title=body.title, text=text))
    db.add(resume)
    db.commit()
    return to_dict(resume)


# List saved resumes with search and sorting
@router.get("/resumes", summary="List saved resumes")
def list_resumes(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                 q: str | None = None, sort: str = "-updated_at", db: Session = Depends(get_db)):
    stmt = select(Resume).where(Resume.user_id == USER_ID)
    # Search in resume title and text
    if q:
        stmt = stmt.where(Resume.title.ilike(f"%{q}%") | Resume.text.ilike(f"%{q}%"))
    stmt = apply_sort(stmt, Resume, sort, ("title", "created_at", "updated_at"))
    return paginate(db, stmt, page, page_size, lambda r: to_dict(r, exclude=("structured",)))


# Return one saved resume
@router.get("/resumes/{resume_id}")
def get_resume(resume_id: int, db: Session = Depends(get_db)):
    return to_dict(get_or_404(db, Resume, resume_id, "Resume"))


# Update a resume and keep a copy as a new version
@router.put("/resumes/{resume_id}", summary="Update a resume (keeps the old text as a version)")
def update_resume(resume_id: int, body: ResumeUpdate, db: Session = Depends(get_db)):
    resume = get_or_404(db, Resume, resume_id, "Resume")
    # Change the title if a new one is given
    if body.title:
        resume.title = body.title
    # Change the content and add a new version
    if body.text or body.structured:
        resume.text = _text_of(body)
        resume.structured = body.structured or parse_resume(resume.text)
        resume.versions.append(ResumeVersion(version=len(resume.versions) + 1, title=resume.title, text=resume.text))
    db.commit()
    return to_dict(resume)


# Delete a resume with its versions and history
@router.delete("/resumes/{resume_id}", summary="Delete a resume with its versions and analysis history")
def delete_resume(resume_id: int, db: Session = Depends(get_db)):
    db.delete(get_or_404(db, Resume, resume_id, "Resume"))
    db.commit()
    return {"deleted": True, "id": resume_id}


# List all versions of a resume
@router.get("/resumes/{resume_id}/versions")
def resume_versions(resume_id: int, db: Session = Depends(get_db)):
    resume = get_or_404(db, Resume, resume_id, "Resume")
    return {"resume_id": resume.id, "versions": [to_dict(v) for v in resume.versions]}
