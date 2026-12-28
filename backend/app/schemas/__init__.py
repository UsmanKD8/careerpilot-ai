"""Request bodies (Pydantic validates types, lengths and allowed values)."""
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

Method = Literal["tfidf", "hybrid", "semantic"]
Status = Literal["Saved", "Applied", "Interview", "Offered", "Rejected", "Withdrawn"]
Text = Field(default=None, max_length=200_000)


class ResumeSource(BaseModel):
    """Most endpoints accept either raw resume text or the id of a saved resume."""
    text: str | None = Text
    resume_id: int | None = None


class CustomRole(BaseModel):
    """A job the user typed in the frontend ("Add job"). It is scored like a dataset job."""
    id: str = Field(pattern=r"^custom-[a-z0-9-]{1,64}$")
    title: str = Field(min_length=1, max_length=200)
    company: str = Field("", max_length=200)
    location: str = Field("", max_length=300)
    description: str = Field("", max_length=16_000)
    skills: list[str] = Field(default_factory=list, max_length=150)
    country: str | None = Field(None, max_length=100)
    remote: bool | None = None
    category: str | None = Field(None, max_length=100)
    experience_level: str | None = Field(None, max_length=50)
    employment_type: str | None = Field(None, max_length=50)
    source: str | None = Field(None, max_length=120)
    source_url: str | None = Field(None, max_length=4000)
    application_url: str | None = Field(None, max_length=4000)
    published_at: str | None = Field(None, max_length=64)
    date_kind: Literal["published","updated"] | None = None
    expires_at: str | None = Field(None, max_length=64)
    fetched_at: str | None = Field(None, max_length=64)
    kind: Literal["employment", "freelance"] | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    currency: str | None = Field(None, max_length=16)
    salary_period: str | None = Field(None, max_length=40)
    salary_text: str | None = Field(None, max_length=500)
    eligible_locations: list[str] | None = Field(None, max_length=100)
    eligibility_note: str | None = Field(None, max_length=1000)
    timezone_restrictions: list[float] | None = Field(None, max_length=100)

    # Check that an imported job has at least one skill
    @model_validator(mode="after")
    def validate_required_skills(self):
        # Only live listings may have no skills
        if not self.skills and not self.id.startswith("custom-live-"):
            raise ValueError("Enter at least one required skill for imported jobs")
        return self

    # Accept only safe web links
    @field_validator("source_url", "application_url")
    @classmethod
    def safe_public_url(cls, value):
        # An empty link is allowed
        if not value:
            return None
        try:
            parsed = urlsplit(value)
            # Reject unsafe or badly formed links
            if (any(ord(c) <= 32 for c in value) or parsed.scheme not in ("https", "http")
                    or not parsed.hostname or parsed.username or parsed.password):
                raise ValueError("Source links must be public HTTP(S) URLs without credentials")
        except ValueError as error:
            raise ValueError("Invalid public source URL") from error
        return value


# Filters used in job search
class JobFilters(BaseModel):
    category: str | None = Field(None, max_length=100)
    country: str | None = Field(None, max_length=100)
    location: str | None = Field(None, max_length=100)
    title: str | None = Field(None, max_length=120)
    experience_level: str | None = Field(None, max_length=50)
    employment_type: str | None = Field(None, max_length=50)
    remote: bool | None = None


# Input for resume analysis
class AnalyzeIn(ResumeSource):
    top_n: int = Field(25, ge=1, le=100)
    method: Method = "hybrid"
    custom: list[CustomRole] = Field(default_factory=list, max_length=100)
    include_ids: list[str] = Field(default_factory=list, max_length=200)   # always return these jobs too
    filters: JobFilters | None = None


# One tracked application in the workspace
class WorkspaceEntry(BaseModel):
    stage: Literal["Applied", "Interview", "Offer", "Closed"]
    note: str = Field("", max_length=10_000)
    date: str = Field("", max_length=10)


class WorkspaceIn(BaseModel):
    """The React frontend's single-user state: bookmarks, application notes, custom jobs."""
    saved: list[str] = Field(default_factory=list, max_length=500)
    records: dict[str, WorkspaceEntry] = Field(default_factory=dict, max_length=500)
    custom: list[CustomRole] = Field(default_factory=list, max_length=100)


# Input for resume parsing
class ParseIn(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)


# Input for job recommendations
class RecommendIn(ResumeSource):
    method: Method = "hybrid"
    top_n: int = Field(25, ge=1, le=100)
    skills: list[str] | None = Field(None, max_length=200)
    filters: JobFilters | None = None


# Input for comparing the matching methods
class CompareIn(ResumeSource):
    top_n: int = Field(10, ge=1, le=50)
    filters: JobFilters | None = None


# Input for the what-if skill simulation
class SimulateIn(ResumeSource):
    job_id: str
    add_skills: list[str] = Field(min_length=1, max_length=20)
    method: Method = "hybrid"


# Input for skill extraction
class SkillExtractIn(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)


# Input for the skill gap of one job
class GapIn(ResumeSource):
    job_id: str
    skills: list[str] | None = Field(None, max_length=200)
    top_n: int = Field(25, ge=1, le=100)


# Input for ranking missing skills
class PriorityIn(ResumeSource):
    target_role: str | None = None
    skills: list[str] | None = Field(None, max_length=200)
    top_n: int = Field(25, ge=1, le=100)


# Input for creating a roadmap
class RoadmapIn(ResumeSource):
    target_role: str | None = None
    job_id: str | None = None
    skills: list[str] | None = Field(None, max_length=200)
    missing_skills: list[str] | None = Field(None, max_length=50)
    max_skills: int = Field(10, ge=1, le=25)
    save: bool = True


# Input to mark a milestone as done
class MilestonePatch(BaseModel):
    completed: bool


# Input for saving a resume
class ResumeIn(BaseModel):
    title: str = Field("My resume", min_length=1, max_length=200)
    text: str | None = Text
    structured: dict | None = None      # resume JSON from the CV builder


# Input for updating a resume
class ResumeUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    text: str | None = Text
    structured: dict | None = None


# Input for searching jobs
class JobSearchIn(JobFilters):
    q: str | None = Field(None, max_length=200)
    skill: str | None = None
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    sort: str = "title"


# Input for saving a job
class SavedJobIn(BaseModel):
    job_id: str
    note: str | None = Field(None, max_length=2000)


# Input for adding an application
class ApplicationIn(BaseModel):
    job_id: str | None = None
    job_title: str | None = Field(None, max_length=300)
    company: str | None = Field(None, max_length=200)
    status: Status = "Saved"
    notes: str | None = Field(None, max_length=5000)


# Input for updating an application
class ApplicationPatch(BaseModel):
    status: Status | None = None
    notes: str | None = Field(None, max_length=5000)
    note: str | None = Field(None, max_length=2000, description="Note for the status change history")


# Input for user settings
class SettingsIn(BaseModel):
    theme: Literal["light", "dark"] | None = None
    matching_method: Method | None = None
    top_n: int | None = Field(None, ge=1, le=100)
    target_role: str | None = Field(None, max_length=120)
    preferred_location: str | None = Field(None, max_length=120)
    ai_consent: bool | None = None
    name: str | None = Field(None, max_length=120)
    email: str | None = Field(None, max_length=200)


# Shared input for AI features, including user consent
class AIBase(ResumeSource):
    consent_external_ai: bool = Field(False, description="Explicit consent to send resume text to Gemini")


# Input for the AI CV draft
class CVDraftIn(BaseModel):
    notes: str = Field(min_length=20, max_length=4000)
    consent_external_ai: bool = False


# Input for the AI summary
class SummaryIn(AIBase):
    target_role: str | None = Field(None, max_length=120)


# Input for the cover letter
class CoverLetterIn(AIBase):
    job_id: str | None = None
    job_title: str | None = Field(None, max_length=300)
    job_description: str | None = Field(None, max_length=20_000)
    company: str | None = Field(None, max_length=200)
    tone: Literal["professional", "friendly", "formal", "confident"] = "professional"
    save: bool = False


# Input for improving bullet points
class BulletsIn(BaseModel):
    bullets: list[str] = Field(min_length=1, max_length=30)
    tone: Literal["professional", "friendly", "formal", "confident"] = "professional"
    consent_external_ai: bool = False


# Input for tailoring a resume to a job
class TailorIn(AIBase):
    job_id: str | None = None
    job_title: str | None = Field(None, max_length=300)
    job_description: str | None = Field(None, max_length=20_000)
