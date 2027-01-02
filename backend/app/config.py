"""Application settings. Everything comes from environment variables (or backend/.env)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env(path):
    """Tiny .env reader so we do not need an extra dependency."""
    # Read the .env file only if it exists
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            # Skip comments and lines without a value
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"'))


_load_env(BASE_DIR / ".env")


# All application settings in one place
class Settings:
    # Read every setting from the environment or use its default
    def __init__(self):
        env = os.environ.get
        self.data_dir = BASE_DIR / "data"
        self.artifacts_dir = Path(env("ARTIFACTS_DIR", BASE_DIR / "artifacts"))
        self.database_url = env("DATABASE_URL", f"sqlite:///{(BASE_DIR / 'careerpilot.db').as_posix()}")
        processed = self.data_dir / "processed" / "jobs.csv"
        self.sample_csv = self.data_dir / "samples" / "jobs_sample.csv"
        # Real processed dataset if it exists, otherwise the small bundled sample.
        self.jobs_csv = Path(env("JOBS_CSV") or (processed if processed.exists() else self.sample_csv))
        # Prebuilt React frontend, served at / when the folder exists (the frontend itself is not part of this backend).
        self.frontend_dist = Path(env("FRONTEND_DIST") or BASE_DIR.parent / "frontend" / "dist")
        self.skills_json = self.data_dir / "skills" / "skills.json"
        self.roadmap_json = self.data_dir / "skills" / "roadmap_graph.json"
        self.max_upload_bytes = 5 * 1024 * 1024
        self.cors_origins = env("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        # Hybrid matching weights (configurable, must sum to 1).
        self.w_skill = float(env("W_SKILL", 0.40))
        self.w_tfidf = float(env("W_TFIDF", 0.60))
        # Experimental semantic hybrid weights.
        self.w_sem = float(env("W_SEM", 0.40))
        self.w_sem_tfidf = float(env("W_SEM_TFIDF", 0.25))
        self.w_sem_skill = float(env("W_SEM_SKILL", 0.35))
        # Shortlist size: the hybrid formulas re-rank only the N most text-similar jobs (0 = score all jobs).
        self.candidate_pool = int(env("CANDIDATE_POOL", 50))
        self.semantic_pool = int(env("SEMANTIC_POOL", 200))
        self.semantic_model = env("SEMANTIC_MODEL", "all-MiniLM-L6-v2")
        self.gemini_api_key = env("GEMINI_API_KEY", "")
        self.gemini_model = env("GEMINI_MODEL", "gemini-2.5-flash")
        self.random_seed = 42


settings = Settings()
