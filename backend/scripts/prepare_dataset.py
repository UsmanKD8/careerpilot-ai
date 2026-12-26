"""Turn a raw job-postings CSV into data/processed/jobs.csv (the normalized schema).

Usage (from backend/):
    python scripts/prepare_dataset.py                       # bundled LinkedIn preset
    python scripts/prepare_dataset.py --input my.csv --source my_dataset --map title=job_title description=jd

Any CSV works as long as --map tells us which raw column holds each normalized field.
Steps: missing values -> HTML cleaning -> normalisation -> duplicate removal -> skill
extraction -> category / level / type / location normalisation -> validation.
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import settings  # noqa: E402
from app.ml.preprocessing import clean_html  # noqa: E402
from app.services.skill_extractor import get_extractor  # noqa: E402
from app.utils.dataset import COLUMNS, categorize, normalize_level, normalize_location, normalize_type  # noqa: E402

# normalized field -> raw column, for the dataset we ship instructions for
LINKEDIN = {"id": "job_id", "title": "title", "description": "description", "location": "location",
            "experience_level": "formatted_experience_level", "employment_type": "formatted_work_type",
            "salary_min": "min_salary", "salary_max": "max_salary", "currency": "currency",
            "salary_period": "pay_period", "remote": "remote_allowed", "application_url": "application_url"}
DEFAULT_INPUT = settings.data_dir / "raw" / "linkedin" / "job_postings.csv"


def prepare(raw, mapping, source, min_skills=3, max_rows=20000):
    steps = {"original_rows": len(raw)}
    frame = pd.DataFrame({field: raw[column] for field, column in mapping.items() if column in raw})
    for field in [*COLUMNS, "salary_period"]:
        if field not in frame:
            frame[field] = None
    if frame.id.isna().all():
        frame["id"] = range(1, len(frame) + 1)

    # 1. Missing values: a posting without a title or description is unusable.
    frame = frame.dropna(subset=["title", "description"])
    steps["after_missing_title_or_description"] = len(frame)

    # 2. HTML cleaning + whitespace normalisation.
    frame["title"] = frame.title.map(clean_html)
    frame["description"] = frame.description.map(clean_html).str.slice(0, 6000)
    frame = frame[frame.description.str.len() >= 200]
    steps["after_short_description_removed"] = len(frame)

    # 3. Duplicate removal (same id, or the same title + description reposted).
    frame = frame.drop_duplicates("id")
    frame = frame[~frame.assign(t=frame.title.str.lower(), d=frame.description.str.lower()).duplicated(["t", "d"])]
    steps["after_duplicates_removed"] = len(frame)

    # 4. Skill extraction from the description (technical / domain skills only).
    extractor = get_extractor()
    frame["skills"] = [extractor.names(f"{t}. {d}", include_soft=False) for t, d in zip(frame.title, frame.description)]
    frame = frame[frame.skills.map(len) >= min_skills]
    steps[f"after_min_{min_skills}_skills"] = len(frame)

    # 5. Normalisation of category, level, type, location, remote flag, salary.
    frame["category"] = frame.title.map(categorize)
    frame["experience_level"] = [normalize_level(v, t) for v, t in zip(frame.experience_level, frame.title)]
    frame["employment_type"] = frame.employment_type.map(normalize_type)
    frame["location"] = frame.location.map(normalize_location)
    remote_text = (frame.title + " " + frame.location.fillna("")).str.contains("remote", case=False)
    frame["remote"] = frame.remote.map(lambda v: True if str(v).lower() in ("1", "1.0", "true") else None)
    frame.loc[remote_text, "remote"] = True
    for column in ("salary_min", "salary_max"):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["source"] = source
    frame["id"] = frame.id.astype(str)
    frame["skills"] = frame.skills.map("|".join)

    # 6. Size cap: keep every named category, sample down "Other" first (fixed seed).
    if len(frame) > max_rows:
        named = frame[frame.category != "Other"]
        other = frame[frame.category == "Other"]
        keep_other = max(0, max_rows - len(named))
        frame = pd.concat([named.head(max_rows), other.sample(min(keep_other, len(other)), random_state=42)])
    steps["final_rows"] = len(frame)

    # 7. Validation.
    assert frame.id.is_unique, "ids must be unique"
    assert frame[["id", "title", "description", "skills"]].notna().all().all(), "required fields missing"
    report = {"source": source, "steps": steps,
              "categories": frame.category.value_counts().to_dict(),
              "experience_levels": frame.experience_level.fillna("unknown").value_counts().to_dict(),
              "employment_types": frame.employment_type.fillna("unknown").value_counts().to_dict(),
              "null_share": frame[COLUMNS].isna().mean().round(3).to_dict(),
              "skills_per_job_mean": round(float(frame.skills.str.count(r"\|").add(1).mean()), 2)}
    return frame[[*COLUMNS, "salary_period"]].reset_index(drop=True), report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--source", default="linkedin-job-postings (Hugging Face: xanderios/linkedin-job-postings, MIT)")
    parser.add_argument("--map", nargs="*", default=[], help="normalized=raw column pairs; default is the LinkedIn preset")
    parser.add_argument("--max-rows", type=int, default=20000)
    parser.add_argument("--min-skills", type=int, default=3, help="drop postings with fewer detected skills")
    parser.add_argument("--output", type=Path, default=settings.data_dir / "processed" / "jobs.csv")
    args = parser.parse_args()
    if not args.input.exists():
        sys.exit(f"Raw dataset not found: {args.input}\nSee README.md > Dataset setup. The app keeps using the sample dataset.")
    mapping = dict(pair.split("=", 1) for pair in args.map) or LINKEDIN
    jobs, report = prepare(pd.read_csv(args.input, low_memory=False), mapping, args.source, args.min_skills, args.max_rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    jobs.to_csv(args.output, index=False)
    args.output.with_name("dataset_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
