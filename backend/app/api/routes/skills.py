"""Skill dictionary, extraction, gap analysis and learning priority."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Skill
from app.repositories import resume_text, to_dict
from app.schemas import GapIn, PriorityIn, SkillExtractIn
from app.services.skill_extractor import extract_skills
from app.services.skill_gap import skill_gap, skill_priorities
from app.utils.exceptions import AppError

router = APIRouter(prefix="/api/skills", tags=["Skills"])


@router.get("", summary="The skill knowledge base (filter by category or search text)")
def list_skills(category: str | None = None, q: str | None = None, db: Session = Depends(get_db)):
    stmt = select(Skill).order_by(Skill.category, Skill.name)
    if category:
        stmt = stmt.where(Skill.category.ilike(category))
    if q:
        stmt = stmt.where(Skill.name.ilike(f"%{q}%"))
    skills = [to_dict(s) for s in db.scalars(stmt)]
    return {"total": len(skills), "categories": sorted({s["category"] for s in skills}), "skills": skills}


@router.post("/extract", summary="Extract skills from any text, with category and evidence")
def extract(body: SkillExtractIn):
    result = extract_skills(body.text)
    by_category = {}
    for skill in result["skills"]:
        by_category.setdefault(skill["category"], []).append(skill["name"])
    return {"count": len(result["skills"]), "skills": result["skills"], "by_category": by_category,
            "negated": result["negated"],
            "note": "Presence only. Proficiency is not inferred from how often a skill is mentioned."}


def _source(db, body):
    if body.skills and not (body.text or body.resume_id):
        return ""
    return resume_text(db, body)


@router.post("/gap", summary="Skill gap for one selected job")
def gap(body: GapIn, db: Session = Depends(get_db)):
    return skill_gap(_source(db, body), body.job_id, body.top_n, body.skills)


@router.post("/priority", summary="Most valuable missing skills across the top recommended jobs")
def priority(body: PriorityIn, db: Session = Depends(get_db)):
    text = _source(db, body)
    if not text and not body.skills:
        raise AppError("Provide resume text, a resume_id or a skills list.", "EMPTY_TEXT")
    return skill_priorities(text or " ".join(body.skills), body.top_n, body.target_role, body.skills)
