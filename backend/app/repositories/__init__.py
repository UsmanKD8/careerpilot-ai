"""Small database helpers shared by the routes (pagination, sorting, lookups, seeding)."""
import json
import math

from sqlalchemy import delete, func, insert, select

from app.config import settings
from app.models import AppMeta, Job, Resume, Skill, UserPreference, UserProfile
from app.utils.exceptions import AppError, not_found

USER_ID = 1   # single-user university demo


# Convert a database row to a dictionary
def to_dict(obj, exclude=()):
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns if c.name not in exclude}


# Get one row by id, or return a 404 error
def get_or_404(db, model, item_id, what="Item"):
    obj = db.get(model, item_id)
    # Stop if the row is missing or belongs to another user
    if obj is None or getattr(obj, "user_id", USER_ID) != USER_ID:
        raise not_found(what)
    return obj


def apply_sort(stmt, model, sort, allowed):
    """sort='title' ascending, sort='-created_at' descending. Only whitelisted columns."""
    name = (sort or "").lstrip("-")
    # Allow sorting only by approved columns
    if name not in allowed:
        raise AppError(f"Cannot sort by '{name}'. Allowed: {', '.join(allowed)}.", "INVALID_SORT")
    column = getattr(model, name)
    return stmt.order_by(column.desc() if sort.startswith("-") else column.asc())


# Return one page of results with the total count
def paginate(db, stmt, page=1, page_size=20, serialize=to_dict):
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = db.scalars(stmt.limit(page_size).offset((page - 1) * page_size)).all()
    return {"items": [serialize(r) for r in rows], "total": total, "page": page, "page_size": page_size,
            "pages": max(1, math.ceil(total / page_size))}


# Create the default user if there is none
def ensure_user(db):
    user = db.get(UserProfile, USER_ID)
    # First run: add the default user
    if user is None:
        user = UserProfile(id=USER_ID, name=None, preferences=UserPreference())
        db.add(user)
        db.commit()
    return user


def resume_text(db, body):
    """Resolve 'text or resume_id' request bodies to resume text."""
    # Use the text sent in the request
    if body.text and body.text.strip():
        return body.text
    # Otherwise use the saved resume
    if body.resume_id is not None:
        return get_or_404(db, Resume, body.resume_id, "Resume").text
    raise AppError("Provide resume text or a saved resume_id.", "EMPTY_TEXT")


def seed_reference_data(db, index, force=False):
    """Load jobs (with cluster labels) and the skill dictionary into SQLite when the dataset changed."""
    meta = db.get(AppMeta, "dataset_hash")
    # Skip seeding when the same dataset is already loaded
    if meta and meta.value == index.hash and not force:
        return False
    db.execute(delete(Job))
    frame = index.frame
    records = [{"id": r.id, "title": r.title[:300], "company": r.company, "location": r.location,
                "description": r.description, "skills": list(r.required), "experience_level": r.experience_level,
                "employment_type": r.employment_type, "salary_min": r.salary_min, "salary_max": r.salary_max,
                "currency": r.currency, "remote": r.remote, "category": r.category,
                "application_url": r.application_url, "source": r.source, "cluster": int(index.labels[i])}
               for i, r in enumerate(frame.itertuples(index=False))]
    for start in range(0, len(records), 2000):
        db.execute(insert(Job), records[start:start + 2000])
    db.execute(delete(Skill))
    knowledge = json.loads(settings.skills_json.read_text(encoding="utf-8"))
    db.execute(insert(Skill), [{"name": name, "category": category, "aliases": aliases,
                                "type": "soft" if category in ("Communication", "Leadership") else "technical"}
                               for category, skills in knowledge.items() for name, aliases in skills.items()])
    db.merge(AppMeta(key="dataset_hash", value=index.hash))
    db.commit()
    return True
