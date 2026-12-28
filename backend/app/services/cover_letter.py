"""AI writing assistant: optional Gemini, with a local template fallback that always works.

Rules that both paths follow: only facts found in the resume are used. No invented
qualifications, experience, achievements or skills. Gemini is called only when
(a) GEMINI_API_KEY is set on the server and (b) the request carries explicit consent.
Emails, phone numbers and links are removed from anything sent to the external service.
The API key never leaves the backend.
"""
import re

import httpx

from app.config import settings
from app.services.resume_parser import parse_resume
from app.services.skill_extractor import get_extractor, strip_identifiers

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
RULES = ("You are a careful career-writing assistant. Use ONLY facts that appear in the resume text. "
         "Never invent qualifications, employers, dates, numbers, achievements or skills. "
         "If information is missing, leave it out. Plain text only.\n\n")
WEAK_OPENERS = re.compile(r"^(?:i\s+)?(?:was\s+|am\s+)?(?:responsible for|worked on|helped (?:to |with )?|"
                          r"tasked with|duties included|involved in|assisted (?:in|with))\s+", re.I)
GERUNDS = {"building": "Built", "creating": "Created", "developing": "Developed", "managing": "Managed",
           "designing": "Designed", "analyzing": "Analyzed", "analysing": "Analysed", "testing": "Tested",
           "writing": "Wrote", "leading": "Led", "maintaining": "Maintained", "implementing": "Implemented",
           "cleaning": "Cleaned", "preparing": "Prepared", "automating": "Automated", "training": "Trained"}


def _gemini(prompt):
    """Call Gemini. Returns (text, None) or (None, reason). Never raises."""
    try:
        response = httpx.post(GEMINI_URL.format(model=settings.gemini_model),
                              headers={"x-goog-api-key": settings.gemini_api_key},
                              json={"contents": [{"parts": [{"text": RULES + prompt}]}]}, timeout=20)
        # The free Gemini limit was reached
        if response.status_code == 429:
            return None, "The AI service rate limit was reached."
        response.raise_for_status()
        return response.json()["candidates"][0]["content"]["parts"][0]["text"].strip(), None
    except Exception as error:
        return None, f"The AI service is unavailable ({type(error).__name__})."


def _generate(prompt, consent, local):
    """Try Gemini when allowed, otherwise (or on any failure) use the local template."""
    reason = None
    # Do not send data without the user's consent
    if not consent:
        reason = "No consent to send resume data to an external AI service."
    # Gemini cannot be used without an API key
    elif not settings.gemini_api_key:
        reason = "GEMINI_API_KEY is not configured on the server."
    else:
        text, reason = _gemini(strip_identifiers(prompt))
        # Gemini answered, so return its text
        if text:
            return {"text": text, "generated_by": "generative_ai", "model": settings.gemini_model, "fallback_reason": None}
    return {"text": local(), "generated_by": "local_template", "model": None, "fallback_reason": reason}


# Get the main facts from the resume
def _facts(resume_text):
    parsed = parse_resume(resume_text)
    education = parsed["education"][0] if parsed["education"] else {}
    experience = parsed["experience"][0] if parsed["experience"] else {}
    return parsed, education, experience


# Write a short professional summary
def summary(resume_text, target_role=None, consent=False):
    # Build the summary without AI
    def local():
        parsed, education, experience = _facts(resume_text)
        skills = parsed["technical_skills"][:6]
        sentences = []
        who = education.get("degree") and f"{education['degree']} {'graduate' if experience.get('title') else 'student'}"
        who = experience.get("title") or who
        # Start with the job title or degree
        if who:
            sentences.append(f"{who}{' at ' + experience['company'] if experience.get('company') else ''}"
                             f"{' with ' if skills else ''}{'hands-on skills in ' + _join(skills) if skills else ''}.")
        # Otherwise start with the skills
        elif skills:
            sentences.append(f"Candidate with hands-on skills in {_join(skills)}.")
        # Mention up to two projects
        if parsed["projects"]:
            names = [p["name"] for p in parsed["projects"][:2]]
            sentences.append(f"Built {len(parsed['projects'])} project(s) including {_join(names)}.")
        # Mention the target role
        if target_role:
            sentences.append(f"Seeking a {target_role} role.")
        return " ".join(sentences) or "Add your education, skills and projects to generate a summary."

    prompt = f"Write a 2-3 sentence professional resume summary{' for a ' + target_role + ' role' if target_role else ''}.\n\nRESUME:\n{resume_text}"
    return _generate(prompt, consent, local)


# Write a cover letter for a job
def cover_letter(resume_text, job_title, job_description="", company=None, tone="professional", consent=False):
    extractor = get_extractor()

    # Build the letter without AI
    def local():
        parsed, education, experience = _facts(resume_text)
        job_skills = set(extractor.names(f"{job_title}. {job_description}"))
        relevant = [s for s in parsed["technical_skills"] if s in job_skills]
        mine = relevant or parsed["technical_skills"][:5]
        role = f"{job_title} position{' at ' + company if company else ''}"
        opening = {
            "professional": f"I am writing to apply for the {role}.",
            "friendly": f"I would love to be considered for the {role}.",
            "formal": f"Please accept my application for the {role}.",
            "confident": f"I am interested in contributing my skills to the {role}.",
        }
        lines = ["Dear Hiring Manager,", "", opening.get(tone, opening["professional"])]
        # Mention the relevant skills
        if mine:
            suffix = " and these overlap with the role's listed skills" if relevant else ""
            lines.append(f"My resume lists {_join(mine[:6])}{suffix}.")
        # Mention the work experience
        if experience.get("title"):
            lines.append(f"I have worked as {experience['title']}{' at ' + experience['company'] if experience.get('company') else ''}.")
        # Mention the education
        if education.get("degree"):
            lines.append(f"My education includes {education['degree']}{' at ' + education['institution'] if education.get('institution') else ''}.")
        # Mention one project
        if parsed["projects"]:
            project = parsed["projects"][0]
            lines.append(f"One relevant project is {project['name'].rstrip('.')}{': ' + project['description'].rstrip('.') if project['description'] else ''}.")
        lines += ["", "I would welcome the chance to discuss how I can contribute to your team.", "",
                  "Sincerely,", parsed["name"] or "[Your name]"]
        return "\n".join(lines)

    prompt = (f"Write a {tone} cover letter (max 250 words) for the job below.\n\nJOB TITLE: {job_title}\n"
              f"COMPANY: {company or 'not given'}\nJOB DESCRIPTION:\n{job_description[:3000]}\n\nRESUME:\n{resume_text}")
    return _generate(prompt, consent, local)


# Improve one bullet point with simple rules
def _improve_one(bullet):
    text = WEAK_OPENERS.sub("", re.sub(r"\s+", " ", bullet).strip(" -•*"))
    first, _, rest = text.partition(" ")
    text = f"{GERUNDS.get(first.lower(), first[:1].upper() + first[1:])} {rest}".strip()
    # End the sentence with a full stop
    if text and text[-1] not in ".!?":
        text += "."
    notes = []
    # Suggest adding a number if there is none
    if not re.search(r"\d", text):
        notes.append("No number found. Add a real metric if you have one (size, time saved, accuracy).")
    # Suggest more detail if the bullet is too short
    if len(text.split()) < 6:
        notes.append("Very short. Say what you did, with which tool, and the result.")
    return {"original": bullet, "improved": text, "notes": notes}


# Improve all bullets with AI, or with rules as a fallback
def improve_bullets(bullets, tone="professional", consent=False):
    local_rows = [_improve_one(b) for b in bullets if b.strip()]
    prompt = (f"Rewrite each resume bullet in a {tone} tone with a strong action verb and correct grammar. "
              "Keep every fact and number exactly as given, add none. One bullet per line, same order.\n\n"
              + "\n".join(f"- {b}" for b in bullets))
    result = _generate(prompt, consent, lambda: "\n".join(r["improved"] for r in local_rows))
    # Gemini rewrote the bullets
    if result["generated_by"] == "generative_ai":
        lines = [l.strip(" -•*") for l in result["text"].splitlines() if l.strip(" -•*")]
        # Use the AI lines only if the count matches
        if len(lines) == len(local_rows):
            for row, line in zip(local_rows, lines):
                row["improved"] = line
        else:                                   # unexpected format: keep the safe local version
            result.update(generated_by="local_template", model=None,
                          fallback_reason="The AI answer did not match the bullets one-to-one.")
    return {"bullets": local_rows, **{k: result[k] for k in ("generated_by", "model", "fallback_reason")}}


def tailor_resume(resume_text, job_title, job_description="", required_skills=None, consent=False):
    """Suggest how to tailor the resume to a job, using only skills the resume already shows."""
    extractor = get_extractor()
    parsed = parse_resume(resume_text)
    have = [*parsed["technical_skills"], *parsed["soft_skills"]]
    wanted = list(dict.fromkeys([*(extractor.canonical(s) for s in required_skills or []),
                                 *extractor.names(f"{job_title}. {job_description}")]))
    matched = [s for s in wanted if s in have]
    missing = [s for s in wanted if s not in have]
    ordered = matched + [s for s in parsed["technical_skills"] if s not in matched]

    # Build the suggestions without AI
    def local():
        lines = [f"Tailoring suggestions for: {job_title}", ""]
        # List the skills that match the job
        if matched:
            lines += [f"1. Move these matching skills to the top of your Skills section: {_join(matched)}.",
                      f"2. Mention them in your summary and in project bullets where you really used them."]
        else:
            lines.append("1. None of the job's detected skills appear in your resume yet.")
        # List the missing skills
        if missing:
            lines.append(f"3. Not detected in your resume: {_join(missing)}. Add them only if you truly have them.")
        lines += ["", "Suggested skills order: " + ", ".join(ordered)]
        return "\n".join(lines)

    prompt = (f"Give 4-6 concrete suggestions to tailor this resume to the job. Only reorder or rephrase existing "
              f"content. Skills the candidate lacks must be listed as gaps, never added.\n\nJOB: {job_title}\n"
              f"{job_description[:3000]}\n\nRESUME:\n{resume_text}")
    result = _generate(prompt, consent, local)
    return {**result, "matched_skills": matched, "missing_skills_not_added": missing, "suggested_skill_order": ordered}


# Join items as "a, b and c"
def _join(items):
    items = list(items)
    return ", ".join(items[:-1]) + (" and " if len(items) > 1 else "") + items[-1] if items else ""
