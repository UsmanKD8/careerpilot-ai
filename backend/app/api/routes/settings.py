"""User preferences (single-user demo)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import settings as app_settings
from app.database import get_db
from app.repositories import ensure_user, to_dict
from app.schemas import SettingsIn

router = APIRouter(prefix="/api/settings", tags=["Settings"])


# Convert user settings to JSON (never includes the API key)
def _view(user):
    return {"name": user.name, "email": user.email,
            **to_dict(user.preferences, exclude=("id", "user_id", "created_at")),
            "gemini_configured": bool(app_settings.gemini_api_key)}   # a flag only, never the key


# Return the user settings
@router.get("")
def get_settings(db: Session = Depends(get_db)):
    return _view(ensure_user(db))


# Update the user settings
@router.put("")
def update_settings(body: SettingsIn, db: Session = Depends(get_db)):
    user = ensure_user(db)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(user if field in ("name", "email") else user.preferences, field, value)
    db.commit()
    return _view(user)
