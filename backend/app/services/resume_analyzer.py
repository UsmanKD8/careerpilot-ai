"""Resume quality heuristic (0-100) and the combined /api/analyze report.

This is a transparent checklist, not an ATS simulator and not a hiring prediction.
Every point can be explained from the rules below, and the same text always gets the same score.
"""
import re
from collections import Counter

from app.services.job_matcher import recommend
from app.services.resume_parser import BULLET, YEAR, clean_text, parse_resume
from app.utils.exceptions import AppError

WEIGHTS = {"Contact Information": 10, "Professional Summary": 10, "Education": 10, "Technical Skills": 20,
           "Experience or Projects": 20, "Quantified Achievements": 10, "Action Verbs": 10,
           "Structure and Readability": 10}
ACTION_VERBS = {"achieved", "analyzed", "analysed", "architected", "automated", "built", "collaborated", "conducted",
                "created", "delivered", "deployed", "designed", "developed", "engineered", "evaluated",
                "implemented", "improved", "increased", "integrated", "launched", "led", "managed", "migrated",
                "optimized", "optimised", "organized", "presented", "published", "reduced", "researched",
                "resolved", "tested", "trained", "wrote", "cleaned", "visualized", "mentored", "streamlined"}
METRIC = re.compile(r"\d[\d,.]*\s*(?:%|percent|x\b|k\b|\+|users?\b|customers?\b|clients?\b|hours?\b|days?\b|records?\b|"
                    r"rows?\b|requests?\b|students?\b|members?\b|projects?\b|accuracy\b|ms\b|seconds?\b|gb\b|mb\b)|"
                    r"[$€£]\s?\d|(?:rs\.?|pkr|usd)\s?\d", re.I)
GENERIC = ["hardworking", "hard working", "hard-working", "team player", "detail oriented", "detail-oriented",
           "go-getter", "results driven", "results-driven", "self motivated", "self-motivated", "fast learner",
           "quick learner", "think outside the box", "responsible for", "passionate", "dynamic individual"]


def score_resume(text, parsed=None):
    """Return score, per-category breakdown, strengths, weaknesses, missing info and suggestions."""
    text = clean_text(text)
    parsed = parsed or parse_resume(text)
    low = text.lower()
    words = re.findall(r"[^\W\d_]+", low)
    lines = [l for l in text.split("\n") if l.strip()]
    points, tips, missing = {}, {}, []

    # Save the points and tips for one check
    def give(name, value, *suggestions):
        points[name] = int(round(max(0, min(WEIGHTS[name], value))))
        tips[name] = [s for s in suggestions if s]

    # 1. Contact information: email 4, phone 3, a link or location 3.
    links = any(parsed["links"].values())
    for present, label in ((parsed["email"], "email address"), (parsed["phone"], "phone number"),
                           (links or parsed["location"], "LinkedIn / GitHub link or location")):
        # Note the missing contact detail
        if not present:
            missing.append(label)
    give("Contact Information", 4 * bool(parsed["email"]) + 3 * bool(parsed["phone"]) + 3 * bool(links or parsed["location"]),
         not parsed["email"] and "Add a professional email address.",
         not parsed["phone"] and "Add a phone number.",
         not (links or parsed["location"]) and "Add your LinkedIn or GitHub link, or your city.")

    # 2. Professional summary: full marks for 15+ words.
    summary_words = len((parsed["summary"] or "").split())
    # No summary was found
    if not summary_words:
        missing.append("professional summary")
    give("Professional Summary", 10 if summary_words >= 15 else 5 if summary_words else 0,
         not summary_words and "Add a 2-3 sentence summary under a 'Summary' heading.",
         0 < summary_words < 15 and "Expand your summary to 2-3 sentences: who you are, your strongest skills, your goal.")

    # 3. Education: credit evidence inside the Education section, not words or dates from other sections.
    education = parsed["education"]
    has_degree = any(e["degree"] for e in education)
    has_institution = any(e["institution"] for e in education)
    has_year = any(YEAR.search(e["graduation_date"] or "") for e in education)
    # No education was found
    if not education:
        missing.append("education")
    give("Education", 6 * has_degree + 2 * has_institution + 2 * has_year,
         not has_degree and "Add your degree or qualification under an 'Education' heading.",
         bool(education) and not has_institution and "Name your university or college.",
         bool(education) and not has_year and "Add your graduation (or expected graduation) year.")

    # 4. Technical skills: 8 or more different skills = full marks. Frequency is ignored on purpose.
    n_skills = len(parsed["technical_skills"])
    # No technical skills were found
    if not n_skills:
        missing.append("technical skills")
    give("Technical Skills", WEIGHTS["Technical Skills"] * min(n_skills, 8) / 8,
         n_skills < 8 and f"Only {n_skills} technical skill(s) detected. List the tools and technologies you have really used.")

    # 5. Experience OR projects. Student-friendly: a project counts exactly like a job.
    entries = len(parsed["experience"]) + len(parsed["projects"])
    detail_lines = sum(len(e["highlights"]) for e in parsed["experience"]) + \
        sum(len(p["highlights"]) for p in parsed["projects"])
    has_section = entries > 0
    # No experience or projects were found
    if not has_section:
        missing.append("experience or projects")
    give("Experience or Projects", 8 * has_section + 6 * (entries >= 2) + 6 * (detail_lines >= 3),
         not has_section and "Add a 'Projects' or 'Experience' section. Academic projects count.",
         has_section and entries < 2 and "Describe at least two projects or roles.",
         has_section and detail_lines < 3 and "Add 2-3 bullet points per project: what you built, with what, and the result.")

    # 6. Quantified achievements: lines with a real number + unit.
    metric_lines = sum(bool(METRIC.search(l)) for l in lines if not YEAR.fullmatch(l.strip()))
    give("Quantified Achievements", {0: 0, 1: 5, 2: 8}.get(metric_lines, 10),
         metric_lines < 3 and "Quantify results with real numbers (e.g. dataset size, accuracy, time saved, users).")

    # 7. Action verbs: 5 different verbs = full marks.
    verbs = sorted(ACTION_VERBS & set(words))
    give("Action Verbs", WEIGHTS["Action Verbs"] * min(len(verbs), 5) / 5,
         len(verbs) < 5 and "Start bullet points with strong action verbs such as Built, Analyzed, Designed, Reduced.")

    # 8. Structure and readability: start from 10 and subtract for concrete problems.
    structure, notes = 10, []
    sections = parsed["sections_found"]
    # Subtract points if the resume is too short
    if len(words) < 150:
        structure -= 4; notes.append(f"The resume is very short ({len(words)} words). Aim for roughly 300-700 words.")
    # Subtract points if the resume is too long
    elif len(words) > 1200:
        structure -= 3; notes.append(f"The resume is long ({len(words)} words). Keep it to one or two pages.")
    # Subtract points if there are too few sections
    if len(sections) < 3:
        structure -= 3; notes.append("Use clear section headings (Summary, Education, Skills, Projects, Experience).")
    # Subtract a point if there are no bullet points
    if not any(BULLET.match(l) for l in lines):
        structure -= 1; notes.append("Use bullet points for projects and experience.")
    grams = Counter(" ".join(words[i:i + 4]) for i in range(len(words) - 3))
    repeated = [g for g, c in grams.items() if c >= 3]
    # Subtract points for repeated phrases
    if repeated:
        structure -= 2; notes.append(f"Repeated phrase: '{repeated[0]}'. Vary your wording.")
    generic = [g for g in GENERIC if g in low]
    # Subtract points for too many generic phrases
    if len(generic) >= 3:
        structure -= 2; notes.append(f"Generic phrases ({', '.join(generic[:3])}). Replace them with evidence.")
    give("Structure and Readability", structure, *notes)

    breakdown = {name: {"points": points[name], "maximum": maximum} for name, maximum in WEIGHTS.items()}
    lost = sorted(((maximum - points[name], name) for name, maximum in WEIGHTS.items() if points[name] < maximum),
                  reverse=True)
    return {
        "score": sum(points.values()),
        "breakdown": breakdown,
        "strengths": [n for n, m in WEIGHTS.items() if points[n] >= 0.8 * m],
        "weaknesses": [n for n, m in WEIGHTS.items() if points[n] < 0.5 * m],
        "missing_information": missing,
        "suggestions": [tip for _, name in lost for tip in tips[name]],
        "improvement_priorities": [{"category": name, "points_available": gap, "actions": tips[name]} for gap, name in lost],
        "action_verbs_found": verbs,
        "label": "Resume quality heuristic (checklist). Not an ATS score and not a hiring probability.",
    }


def analyze(text, top_n=25, method="hybrid", include_ids=(), filters=None):
    """The report used by POST /api/analyze: skills + quality score + ranked jobs."""
    # Stop if the resume is empty
    if not text or not text.strip():
        raise AppError("Enter resume text first.", "EMPTY_TEXT")
    parsed = parse_resume(text)
    quality = score_resume(text, parsed)
    matches = recommend(text, method, top_n, include_ids=include_ids, filters=filters)
    return {"skills": matches["skills"], "score": quality["score"], "breakdown": quality["breakdown"],
            "suggestions": quality["suggestions"], "jobs": matches["jobs"],
            # additional fields (do not break the original contract)
            "strengths": quality["strengths"], "weaknesses": quality["weaknesses"],
            "missing_information": quality["missing_information"],
            "improvement_priorities": quality["improvement_priorities"],
            "skill_details": parsed["skill_details"], "negated_skills": parsed["negated_skills"],
            "profile": {k: parsed[k] for k in ("name", "email", "phone", "location", "links", "summary", "education",
                                               "experience", "projects", "certifications", "languages")},
            "method_used": matches["method_used"], "note": matches["note"], "weights": matches["weights"],
            "total_jobs": matches["total_jobs"], "candidate_jobs": matches["candidate_jobs"], "score_label": quality["label"]}
