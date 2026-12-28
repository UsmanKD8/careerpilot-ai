"""All database tables (SQLAlchemy 2.0 style). Single-user demo: everything belongs to user 1."""
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

APPLICATION_STATUSES = ("Saved", "Applied", "Interview", "Offered", "Rejected", "Withdrawn")


def now():
    """UTC without tzinfo, because SQLite does not store time zones."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Adds created and updated times to a table
class Timestamps:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


# Table for the user profile
class UserProfile(Timestamps, Base):
    __tablename__ = "user_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(200))
    target_role: Mapped[str | None] = mapped_column(String(120))
    preferences: Mapped["UserPreference"] = relationship(back_populates="user", uselist=False, cascade="all, delete-orphan")


# Table for the user preferences
class UserPreference(Timestamps, Base):
    __tablename__ = "user_preferences"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_profiles.id", ondelete="CASCADE"), unique=True)
    theme: Mapped[str] = mapped_column(String(20), default="light")
    matching_method: Mapped[str] = mapped_column(String(20), default="hybrid")
    top_n: Mapped[int] = mapped_column(Integer, default=25)
    target_role: Mapped[str | None] = mapped_column(String(120))
    preferred_location: Mapped[str | None] = mapped_column(String(120))
    ai_consent: Mapped[bool] = mapped_column(Boolean, default=False)   # consent to send resume text to Gemini
    user: Mapped[UserProfile] = relationship(back_populates="preferences")


# Table for saved resumes
class Resume(Timestamps, Base):
    __tablename__ = "resumes"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_profiles.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    structured: Mapped[dict | None] = mapped_column(JSON)
    versions: Mapped[list["ResumeVersion"]] = relationship(back_populates="resume", cascade="all, delete-orphan",
                                                           order_by="ResumeVersion.version")
    analyses: Mapped[list["AnalysisResult"]] = relationship(back_populates="resume", cascade="all, delete-orphan")


# Table for older versions of a resume
class ResumeVersion(Base):
    __tablename__ = "resume_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    resume_id: Mapped[int] = mapped_column(ForeignKey("resumes.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    resume: Mapped[Resume] = relationship(back_populates="versions")


# Table for resume analysis results
class AnalysisResult(Base):
    __tablename__ = "analysis_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    resume_id: Mapped[int] = mapped_column(ForeignKey("resumes.id", ondelete="CASCADE"), index=True)
    score: Mapped[float] = mapped_column(Float)
    breakdown: Mapped[dict] = mapped_column(JSON)
    skills: Mapped[list] = mapped_column(JSON)
    top_job_id: Mapped[str | None] = mapped_column(String(40))
    top_job_title: Mapped[str | None] = mapped_column(String(300))
    top_match_pct: Mapped[float | None] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String(20), default="hybrid")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    resume: Mapped[Resume] = relationship(back_populates="analyses")


# Table for known skills
class Skill(Base):
    __tablename__ = "skills"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    category: Mapped[str] = mapped_column(String(80), index=True)
    type: Mapped[str] = mapped_column(String(20))
    aliases: Mapped[list] = mapped_column(JSON, default=list)


# Table for jobs from the dataset
class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(300), index=True)
    company: Mapped[str | None] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(200), index=True)
    description: Mapped[str] = mapped_column(Text)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    experience_level: Mapped[str | None] = mapped_column(String(30), index=True)
    employment_type: Mapped[str | None] = mapped_column(String(30), index=True)
    salary_min: Mapped[float | None] = mapped_column(Float)
    salary_max: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(10))
    remote: Mapped[bool | None] = mapped_column(Boolean)
    category: Mapped[str] = mapped_column(String(80), index=True)
    application_url: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(200))
    cluster: Mapped[int | None] = mapped_column(Integer, index=True)


class SavedJob(Base):
    """job_id has no DB-level foreign key on purpose: bookmarks survive a dataset re-import."""
    __tablename__ = "saved_jobs"
    __table_args__ = (UniqueConstraint("user_id", "job_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_profiles.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str] = mapped_column(String(40), index=True)
    job_title: Mapped[str] = mapped_column(String(300))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    job: Mapped[Job | None] = relationship(primaryjoin="foreign(SavedJob.job_id) == Job.id", viewonly=True)


# Table for job applications
class Application(Timestamps, Base):
    __tablename__ = "applications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_profiles.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str | None] = mapped_column(String(40), index=True)
    job_title: Mapped[str] = mapped_column(String(300))
    company: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="Saved", index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    history: Mapped[list["ApplicationStatusHistory"]] = relationship(
        back_populates="application", cascade="all, delete-orphan", order_by="ApplicationStatusHistory.id")


# Table for changes in application status
class ApplicationStatusHistory(Base):
    __tablename__ = "application_status_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    application: Mapped[Application] = relationship(back_populates="history")


# Table for learning roadmaps
class LearningRoadmap(Base):
    __tablename__ = "learning_roadmaps"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_profiles.id", ondelete="CASCADE"), index=True)
    target_role: Mapped[str] = mapped_column(String(120))
    plan: Mapped[dict] = mapped_column(JSON)      # the generated, non-progress part of the roadmap
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    milestones: Mapped[list["LearningMilestone"]] = relationship(
        back_populates="roadmap", cascade="all, delete-orphan", order_by="LearningMilestone.position")


# Table for the steps of a roadmap
class LearningMilestone(Base):
    __tablename__ = "learning_milestones"
    id: Mapped[int] = mapped_column(primary_key=True)
    roadmap_id: Mapped[int] = mapped_column(ForeignKey("learning_roadmaps.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    skill: Mapped[str] = mapped_column(String(120))
    level: Mapped[str] = mapped_column(String(20))            # beginner / intermediate / advanced / project
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text)
    effort_hours: Mapped[float] = mapped_column(Float)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    roadmap: Mapped[LearningRoadmap] = relationship(back_populates="milestones")


# Table for saved cover letters
class CoverLetter(Base):
    __tablename__ = "cover_letters"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_profiles.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str | None] = mapped_column(String(40))
    job_title: Mapped[str | None] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text)
    generated_by: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AppMeta(Base):
    """Small key/value table, e.g. which dataset version is loaded in the jobs table."""
    __tablename__ = "app_meta"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
