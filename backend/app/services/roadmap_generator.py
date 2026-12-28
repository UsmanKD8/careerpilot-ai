"""Rule-based learning roadmap built from a skill dependency graph.

1. Start from the skills the user is missing (from the skill gap) plus the standard path of
   the target role. 2. Add prerequisites the user does not have yet (graph walk).
3. Order everything so a prerequisite always comes first (topological sort).
4. Create beginner / intermediate / advanced milestones per skill and one portfolio project.
No links are generated on purpose: we do not invent learning resource URLs.
"""
import json
from functools import lru_cache

from app.config import settings
from app.services.skill_extractor import get_extractor
from app.services.skill_gap import skill_priorities

LEVELS = (
    ("beginner", 0.3, "Learn the fundamentals of {skill}",
     "Understand the core ideas and vocabulary of {skill}. Done when you can explain them in your own words "
     "and finish a small guided exercise without copying."),
    ("intermediate", 0.4, "Apply {skill} to a small task",
     "Practice exercise: use {skill} on a small, realistic task of your own{context}. "
     "Done when it works end to end and you can explain each step."),
    ("advanced", 0.3, "Use {skill} in a real project",
     "Use {skill} inside a larger project, handle at least one tricky case and write down what you learned. "
     "Done when the work is on GitHub (or in your portfolio) with a short README."),
)


# Load the skill dependency graph once
@lru_cache(maxsize=1)
def graph():
    return json.loads(settings.roadmap_json.read_text(encoding="utf-8"))


# Estimate the hours needed to learn a skill
def _effort(skill):
    data = graph()
    category = get_extractor().category.get(skill, "Other")
    return data["effort_hours"].get(skill, data["category_effort"].get(category, 30))


def _with_prerequisites(skills, have):
    """Add every prerequisite the user does not have. Returns {skill: [missing prerequisites]}."""
    prerequisites, needed, stack = graph()["prerequisites"], {}, list(skills)
    while stack:
        skill = stack.pop()
        # Skip skills already added or already known
        if skill in needed or skill in have:
            continue
        needed[skill] = [p for p in prerequisites.get(skill, []) if p not in have]
        stack.extend(needed[skill])
    return needed


def _topological_order(needed, rank):
    """Kahn's algorithm. Among skills that are ready, the one with the best rank goes first."""
    remaining = {skill: set(deps) for skill, deps in needed.items()}
    order = []
    while remaining:
        ready = [s for s, deps in remaining.items() if not deps & remaining.keys()]
        # No skill is ready because of a cycle, so allow all
        if not ready:                      # safety net for an accidental cycle in the JSON
            ready = list(remaining)
        chosen = min(ready, key=lambda s: (rank.get(s, 999), s))
        order.append(chosen)
        del remaining[chosen]
    return order


def generate_roadmap(text, target_role=None, skills=None, missing_skills=None, max_skills=10):
    """Build the roadmap dynamically from the user's current skills."""
    extractor = get_extractor()
    priorities = skill_priorities(text, 25, target_role, skills) if (text or skills) else {
        "target_role": target_role, "candidate_skills": [], "priorities": []}
    target_role = target_role or priorities["target_role"] or "General"
    have = set(priorities["candidate_skills"])
    role_path = [s for s in graph()["role_paths"].get(target_role, [])]
    # Use the missing skills sent by the user
    if missing_skills:                                   # explicit list from the frontend
        wanted = [extractor.canonical(s) for s in missing_skills]
    else:                                                # role path first, then the most valuable gaps
        wanted = [s for s in role_path if s not in have]
        gaps = priorities["priorities"]
        # Keep only the gaps that matter for this role
        if any(row["role_relevance"] > 0 for row in gaps):        # keep gaps that matter for this role
            gaps = [row for row in gaps if row["role_relevance"] > 0]
        wanted += [row["skill"] for row in gaps if row["skill"] not in wanted]
    wanted = [s for s in dict.fromkeys(wanted) if s not in have][:max_skills]
    needed = _with_prerequisites(wanted, have)
    rank = {s: i for i, s in enumerate([*role_path, *wanted])}
    order = _topological_order(needed, rank)
    frequency = {row["skill"]: row for row in priorities["priorities"]}

    steps, milestones = [], []
    for position, skill in enumerate(order, 1):
        hours = _effort(skill)
        row = frequency.get(skill)
        reason = (row["reason"] if row else
                  "Part of the standard path for this role." if skill in role_path else
                  f"Prerequisite for {', '.join(s for s, deps in needed.items() if skill in deps)}.")
        steps.append({"order": position, "skill": skill, "category": extractor.category.get(skill, "Other"),
                      "prerequisites": graph()["prerequisites"].get(skill, []),
                      "missing_prerequisites": needed[skill], "estimated_hours": hours, "reason": reason})
        related = [s for s in order[:position - 1] if s in graph()["prerequisites"].get(skill, [])]
        context = f", combined with {', '.join(related)}" if related else ""
        for level, share, title, description in LEVELS:
            milestones.append({"skill": skill, "level": level, "title": title.format(skill=skill),
                               "description": description.format(skill=skill, context=context),
                               "effort_hours": round(hours * share, 1)})
    project = graph()["role_projects"].get(target_role, graph()["role_projects"]["default"])
    # Add a final portfolio project
    if order:
        milestones.append({"skill": "Portfolio project", "level": "project",
                           "title": f"Portfolio project for {target_role}",
                           "description": f"{project} Use these skills from your roadmap: {', '.join(order[:6])}.",
                           "effort_hours": 40.0})
    return {"target_role": target_role,
            "skills_already_demonstrated": sorted(s for s in role_path if s in have),
            "priority_skills": wanted, "learning_sequence": steps, "milestones": milestones,
            "portfolio_project": project if order else None,
            "estimated_total_hours": round(sum(m["effort_hours"] for m in milestones), 1),
            "note": "Hours are rough planning estimates. The roadmap is rule-based and does not guarantee a job."}
