"""Live discovery: only explicit search criteria reach the public feeds; CV matching stays local."""
from typing import Literal
from fastapi import APIRouter
from pydantic import BaseModel, Field
from app.services.live_jobs import search

router = APIRouter(prefix="/api/live-jobs", tags=["Live Discovery"])


# Allowed input fields for a live job search
class LiveSearchIn(BaseModel):
    title: str = Field("", max_length=120)
    country: str = Field("", max_length=100)
    kind: Literal["employment","freelance"] = "employment"
    remote: bool | None = None
    employment_type: Literal["full_time","part_time","contract","internship","temporary","volunteer","other"] | None = None
    experience_level: Literal["entry","associate","mid-senior","director","executive","internship"] | None = None
    page: int = Field(1, ge=1, le=2000)
    page_size: int = Field(20, ge=1, le=50)
    text: str | None = Field(None, max_length=200000)


# Search live jobs from all online sources
@router.post("/search", summary="Search public remote employment and contract feeds")
def live_search(body: LiveSearchIn):
    return search(**body.model_dump())
