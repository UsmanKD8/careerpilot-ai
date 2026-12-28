"""Job dataset helpers: normalisation rules, the normalized schema and the CSV loader."""
import hashlib
import re

import pandas as pd

from app.services.skill_extractor import get_extractor
from app.utils.exceptions import AppError

COLUMNS = ["id", "title", "company", "location", "description", "skills", "experience_level",
           "employment_type", "salary_min", "salary_max", "currency", "remote", "category",
           "application_url", "source"]
REQUIRED = ["id", "title", "description", "skills"]

# Ordered: the first pattern that matches the job title wins (specific roles before general ones).
CATEGORY_RULES = [
    ("Computer Vision Engineer", r"computer vision|image processing|perception engineer"),
    ("NLP Engineer", r"\bnlp\b|natural language|conversational ai|speech"),
    ("Machine Learning Engineer", r"machine learning|\bml\b|mlops|deep learning"),
    ("AI Engineer", r"\bai\b|artificial intelligence|\bllm\b|generative"),
    ("Data Scientist", r"data scien|research scientist|statistician|quantitative"),
    ("Data Engineer", r"data engineer|\betl\b|big data|data architect|data warehouse|analytics engineer"),
    ("Data Analyst", r"data analy|analytics|\bbi\b|business intelligence|reporting (analyst|intern)|insights"),
    ("Business Analyst", r"business (systems )?analyst|systems analyst|process analyst"),
    ("DevOps Engineer", r"devops|site reliability|\bsre\b|platform engineer|release engineer|build engineer"),
    ("Cybersecurity Analyst", r"security|cyber|penetration|\bsoc\b"),
    ("Cloud Engineer", r"cloud|\baws\b|azure|\bgcp\b"),
    ("Database Administrator", r"database|\bdba\b|sql (developer|engineer)"),
    ("QA Engineer", r"\bqa\b|quality assurance|test (engineer|analyst|automation)|tester|sdet|software test"),
    ("UI/UX Designer", r"\bux\b|\bui\b|user experience|user interface|product designer|interaction design|web designer"),
    ("Mobile Developer", r"android|\bios\b|mobile|flutter|react native"),
    ("Full Stack Developer", r"full[- ]?stack"),
    ("Frontend Developer", r"front[- ]?end|react|angular|javascript|web developer"),
    ("Backend Developer", r"back[- ]?end|\bapi\b|java\b|\.net|c#|node|golang|php|ruby"),
    ("Python Developer", r"python"),
    ("Product Manager", r"product (manager|owner|lead)"),
    ("Software Engineer", r"software|developer|programmer|embedded|firmware|application engineer|solutions architect"),
    ("Project Manager", r"project (manager|coordinator|lead)|program manager|scrum master|delivery manager"),
    ("IT Support", r"\bit\b|help ?desk|system(s)? administrator|network (engineer|administrator)|technical support|desktop support|sysadmin"),
    ("Marketing", r"marketing|\bseo\b|content|social media|brand|communications"),
    ("Finance & Accounting", r"account(ant|ing)|financ|controller|audit|\btax\b|bookkeep|payroll|treasury"),
    ("Sales", r"sales|account (executive|manager)|business development"),
]
LEVELS = {"internship": "internship", "entry level": "entry", "associate": "associate",
          "mid-senior level": "mid-senior", "director": "director", "executive": "executive"}
LEVEL_TITLE_RULES = [("internship", r"\bintern(ship)?\b"), ("executive", r"\b(chief|cto|ceo|cfo|vp|vice president)\b"),
                     ("director", r"\b(director|head of)\b"),
                     ("mid-senior", r"\b(senior|sr|lead|principal|staff|manager)\b"),
                     ("entry", r"\b(junior|jr|entry|graduate|trainee|assistant)\b")]
TYPES = {"full-time": "full_time", "full_time": "full_time", "part-time": "part_time", "part_time": "part_time",
         "contract": "contract", "temporary": "temporary", "internship": "internship",
         "volunteer": "volunteer", "other": "other"}


# Find the job category from its title
def categorize(title):
    low = str(title).lower()
    return next((name for name, pattern in CATEGORY_RULES if re.search(pattern, low)), "Other")


# Convert the experience level to a standard value
def normalize_level(value, title=""):
    level = LEVELS.get(str(value).strip().lower())
    # The dataset already gives a valid level
    if level:
        return level
    low = str(title).lower()
    return next((name for name, pattern in LEVEL_TITLE_RULES if re.search(pattern, low)), None)


# Convert the employment type to a standard value
def normalize_type(value):
    return TYPES.get(str(value).strip().lower())


# Clean the location text
def normalize_location(value):
    text = re.sub(r"\s+", " ", str(value)).strip(" ,")
    return None if text.lower() in ("", "nan", "none", "n/a") else text


def dataset_hash(path):
    """Fingerprint of the dataset file. Used to detect a changed dataset and rebuild the index."""
    return hashlib.sha1(path.read_bytes()).hexdigest()[:16]


def load_jobs(path):
    """Load a jobs CSV into a DataFrame with the normalized schema.

    Minimum columns: id, title, description, skills (pipe separated). Every other column is optional.
    """
    try:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    except Exception as error:
        raise AppError("Cannot read the jobs CSV.", "INVALID_DATASET") from error
    # Stop if required columns are missing
    if not set(REQUIRED).issubset(frame.columns):
        raise AppError("Jobs CSV needs id, title, description and skills columns.", "INVALID_DATASET")
    for column in COLUMNS:
        # Add an empty column if it is missing
        if column not in frame:
            frame[column] = ""
    frame = frame.apply(lambda col: col.str.strip())
    # Stop if rows are incomplete or ids are repeated
    if frame.empty or frame[["id", "title", "description"]].eq("").any().any() or frame.id.duplicated().any():
        raise AppError("Jobs CSV needs complete rows with unique ids.", "INVALID_DATASET")
    extractor = get_extractor()
    frame["required"] = [list(dict.fromkeys(extractor.register_dataset_skill(s) for s in cell.split("|") if s.strip()))
                         for cell in frame.skills]
    frame["category"] = [c or categorize(t) for c, t in zip(frame.category, frame.title)]
    frame["source"] = frame.source.replace("", "sample")
    for column in ("salary_min", "salary_max"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["remote"] = frame.remote.str.lower().map({"true": True, "1": True, "false": False, "0": False})
    frame = frame.astype(object).where(frame.notna(), None).replace("", None)
    return frame.reset_index(drop=True)
