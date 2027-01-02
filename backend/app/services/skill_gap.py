"""Skill gap analysis and learning priority. Everything is computed from the live index."""
import numpy as np

from app.config import settings
from app.services.job_matcher import candidate_skills, get_index, job_result, recommend, score_all


def _role_share(index, category):
    """Share of jobs in `category` that require each skill (relevance to the selected role)."""
    mask = (index.frame.category.fillna("").str.lower() == str(category or "").lower()).to_numpy()
    # No jobs in this category
    if not mask.any():
        return {}
    share = np.asarray(index.skill_matrix[mask].mean(axis=0)).ravel()
    return {index.skill_names[i]: float(share[i]) for i in np.flatnonzero(share)}


def skill_priorities(text, top_n=25, target_role=None, skills=None):
    """Rank the skills that are missing across the top recommended jobs.

    priority = 0.5 x frequency + 0.3 x role relevance + 0.2 x score gain   (all on a 0-1 scale)
      frequency      = jobs in the top N that require the skill / N
      role relevance = share of jobs in the target role category that require it
      score gain     = average match-point gain in those jobs if the skill is learned
                       (skill weight x 100 / number of required skills), scaled by the largest gain
    The dataset has no "required vs preferred" flag, so that factor is not used.
    """
    index = get_index()
    run = recommend(text, "hybrid", top_n, skills=skills)
    jobs = run["jobs"]
    target_role = target_role or (jobs[0]["category"] if jobs else None)
    role_share = _role_share(index, target_role)
    stats = {}
    for job in jobs:
        for skill in job["missing"]:
            entry = stats.setdefault(skill, {"count": 0, "gain": 0.0})
            entry["count"] += 1
            entry["gain"] += settings.w_skill * 100 * index.weighted_coverage([skill], job["required"])
    max_gain = max((s["gain"] / s["count"] for s in stats.values()), default=1.0)
    ranked = []
    for skill, entry in stats.items():
        frequency = entry["count"] / len(jobs)
        gain = entry["gain"] / entry["count"]
        relevance = role_share.get(skill, 0.0)
        ranked.append({"skill": skill, "category": get_category(skill),
                       "jobs_requiring": entry["count"], "jobs_considered": len(jobs),
                       "frequency": round(frequency, 3), "role_relevance": round(relevance, 3),
                       "avg_match_gain_points": round(gain, 2),
                       "priority_score": round(0.5 * frequency + 0.3 * relevance + 0.2 * gain / max_gain, 4),
                       "reason": f"{skill} is required in {entry['count']} of {len(jobs)} recommended jobs."})
    ranked.sort(key=lambda r: (-r["priority_score"], r["skill"]))
    for position, row in enumerate(ranked, 1):
        row["rank"] = position
    return {"target_role": target_role, "jobs_considered": len(jobs), "candidate_skills": run["skills"],
            "formula": "priority = 0.5 x frequency + 0.3 x role_relevance + 0.2 x scaled_score_gain",
            "required_vs_preferred": "not available in this dataset",
            "priorities": ranked}


# Get the category of a skill
def get_category(skill):
    from app.services.skill_extractor import get_extractor
    return get_extractor().category.get(skill, "Other")


def skill_gap(text, job_id, top_n=25, skills=None):
    """Gap for one selected job, with each missing skill ranked by the priority rules above."""
    index = get_index()
    i = index.row(job_id)
    have = candidate_skills(text) if skills is None else candidate_skills("", skills)
    job = job_result(index, i, have, score_all(index, text or " ".join(have), have, "hybrid"), full=False)
    priorities = skill_priorities(text or " ".join(have), top_n, job["category"], skills)
    by_skill = {row["skill"]: row for row in priorities["priorities"]}
    missing = []
    for skill in job["missing"]:
        row = by_skill.get(skill, {})
        missing.append({"skill": skill, "category": get_category(skill),
                        "jobs_requiring": row.get("jobs_requiring", 0),
                        "jobs_considered": priorities["jobs_considered"],
                        "frequency": row.get("frequency", 0.0),
                        "role_relevance": row.get("role_relevance", 0.0),
                        "match_gain_points_for_this_job": round(settings.w_skill * 100 * index.weighted_coverage([skill], job["required"]), 2),
                        "priority_score": row.get("priority_score", 0.0)})
    missing.sort(key=lambda r: (-r["priority_score"], r["skill"]))
    for position, row in enumerate(missing, 1):
        row["learning_priority"] = position
    required = set(job["required"])
    return {"job_id": job["id"], "job_title": job["title"], "category": job["category"],
            "required_skills": job["required"], "matched_skills": job["matched"],
            "missing_skills": [m["skill"] for m in missing], "missing_details": missing,
            "additional_skills": [s for s in have if s not in required],
            "coverage_pct": job["coverage_pct"], "similarity_pct": job["similarity_pct"],
            "match_pct": job["match_pct"], "no_required_skills": job["no_required_skills"],
            "note": "Missing means 'not detected in this resume', not 'you cannot do it'."}
