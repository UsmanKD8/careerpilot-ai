"""Personalized learning roadmap with completion tracking."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import LearningMilestone, LearningRoadmap, now
from app.repositories import USER_ID, get_or_404, resume_text, to_dict
from app.schemas import MilestonePatch, RoadmapIn
from app.services.roadmap_generator import generate_roadmap
from app.services.skill_gap import skill_gap
from app.utils.exceptions import not_found

router = APIRouter(prefix="/api/roadmap", tags=["Roadmap"])


# Convert a roadmap to JSON with its progress
def _view(roadmap):
    done = sum(m.completed for m in roadmap.milestones)
    hours_done = sum(m.effort_hours for m in roadmap.milestones if m.completed)
    return {"id": roadmap.id, "created_at": roadmap.created_at, **roadmap.plan,
            "milestones": [to_dict(m, exclude=("roadmap_id",)) for m in roadmap.milestones],
            "progress": {"completed": done, "total": len(roadmap.milestones),
                         "percent": round(100 * done / len(roadmap.milestones), 1) if roadmap.milestones else 0.0,
                         "hours_completed": round(hours_done, 1)}}


# Create a learning roadmap from missing skills
@router.post("/generate", summary="Generate a roadmap from the user's missing skills and target role")
def generate(body: RoadmapIn, db: Session = Depends(get_db)):
    text = "" if (body.skills and not (body.text or body.resume_id)) else resume_text(db, body)
    target_role, missing = body.target_role, body.missing_skills
    # Find the missing skills of the selected job
    if body.job_id and not missing:                       # roadmap for one selected job
        gap = skill_gap(text, body.job_id, skills=body.skills)
        target_role, missing = target_role or gap["category"], gap["missing_skills"]
    plan = generate_roadmap(text or " ".join(body.skills or []), target_role, body.skills, missing, body.max_skills)
    # Return the plan without saving it
    if not body.save:
        return {"id": None, **plan}
    milestones = plan.pop("milestones")
    roadmap = LearningRoadmap(user_id=USER_ID, target_role=plan["target_role"], plan=plan)
    roadmap.milestones = [LearningMilestone(position=i, **m) for i, m in enumerate(milestones)]
    db.add(roadmap)
    db.commit()
    return _view(roadmap)


# Static path first, then the dynamic one.
@router.patch("/milestones/{milestone_id}", summary="Mark a milestone complete / incomplete")
def update_milestone(milestone_id: int, body: MilestonePatch, db: Session = Depends(get_db)):
    milestone = db.get(LearningMilestone, milestone_id)
    # Stop if the milestone does not exist
    if milestone is None:
        raise not_found("Milestone")
    milestone.completed = body.completed
    milestone.completed_at = now() if body.completed else None
    db.commit()
    return {"milestone": to_dict(milestone), "progress": _view(milestone.roadmap)["progress"]}


# Return one saved roadmap with progress
@router.get("/{roadmap_id}", summary="A saved roadmap with progress")
def get_roadmap(roadmap_id: int, db: Session = Depends(get_db)):
    return _view(get_or_404(db, LearningRoadmap, roadmap_id, "Roadmap"))
