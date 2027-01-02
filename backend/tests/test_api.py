"""API tests: contracts, validation, CRUD, error format, AI fallback."""
from urllib.parse import quote

import httpx
import pytest

from app.config import settings
from tests.conftest import DEMO, STUDENT, make_docx, make_pdf


def is_error(response, status, code):
    body = response.json()
    assert response.status_code == status, body
    assert set(body) >= {"error", "code"} and body["code"] == code and isinstance(body["error"], str)
    return body


# ---- core
def test_health_status_and_docs(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    status = client.get("/api/status").json()
    assert status["dataset"]["jobs"] == 24 and status["dataset"]["is_sample"] is True
    assert status["generative_ai"]["configured"] is False and "api_key" not in str(status).lower()
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert sum(len(methods) for methods in paths.values()) >= 44      # every endpoint of the spec


def test_cors_is_restricted_to_the_local_frontend(client):
    allowed = client.options("/api/analyze", headers={"Origin": "http://localhost:5173",
                                                      "Access-Control-Request-Method": "POST"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    blocked = client.options("/api/analyze", headers={"Origin": "http://evil.example",
                                                      "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in blocked.headers


# ---- /api/extract (raw bytes + X-Filename)
def test_extract_contract(client):
    pdf = client.post("/api/extract", content=make_pdf(["Python and SQL"]), headers={"X-Filename": quote("my résumé.pdf")})
    assert pdf.status_code == 200 and pdf.json()["text"] == "Python and SQL"
    docx = client.post("/api/extract", content=make_docx(["Excel"], ["Power BI"]), headers={"X-Filename": "cv.docx"})
    assert docx.json()["text"] == "Excel\nPower BI"


def test_extract_errors(client):
    is_error(client.post("/api/extract", content=b"x"), 400, "INVALID_FILE")                                  # no header
    is_error(client.post("/api/extract", content=b"x", headers={"X-Filename": "virus.exe"}), 400, "INVALID_FILE")
    is_error(client.post("/api/extract", content=b"", headers={"X-Filename": "cv.pdf"}), 400, "EMPTY_FILE")
    is_error(client.post("/api/extract", content=b"junk", headers={"X-Filename": "cv.pdf"}), 400, "CORRUPTED_FILE")
    is_error(client.post("/api/extract", content=b"a" * (5 * 1024 * 1024 + 1), headers={"X-Filename": "cv.txt"}),
             413, "FILE_TOO_LARGE")
    # path tricks in the file name are reduced to a harmless base name
    safe = client.post("/api/extract", content=b"Python", headers={"X-Filename": quote("../../etc/passwd.txt")})
    assert safe.json()["filename"] == "passwd.txt"


# ---- /api/analyze
def test_analyze_contract(client):
    report = client.post("/api/analyze", json={"text": STUDENT}).json()
    assert {"skills", "score", "breakdown", "suggestions", "jobs"} <= set(report)
    assert isinstance(report["skills"], list) and 0 <= report["score"] <= 100
    assert all(set(v) == {"points", "maximum"} for v in report["breakdown"].values())
    assert sum(v["maximum"] for v in report["breakdown"].values()) == 100
    job = report["jobs"][0]
    assert {"id", "title", "description", "required", "matched", "missing", "similarity_pct", "coverage_pct",
            "match_pct", "cluster"} <= set(job)
    assert isinstance(job["id"], str) and isinstance(job["cluster"], int)
    assert [j["match_pct"] for j in report["jobs"]] == sorted((j["match_pct"] for j in report["jobs"]), reverse=True)
    assert set(job["matched"]) | set(job["missing"]) == set(job["required"])


def test_analyze_validation_errors(client):
    is_error(client.post("/api/analyze", json={"text": "   "}), 400, "EMPTY_TEXT")
    is_error(client.post("/api/analyze", json={}), 400, "EMPTY_TEXT")
    is_error(client.post("/api/analyze", json={"text": "x", "top_n": 0}), 422, "VALIDATION_ERROR")
    is_error(client.post("/api/analyze", json={"text": "x", "method": "magic"}), 422, "VALIDATION_ERROR")
    is_error(client.post("/api/analyze", content=b"not json", headers={"Content-Type": "application/json"}),
             422, "VALIDATION_ERROR")
    is_error(client.get("/api/does-not-exist"), 404, "NOT_FOUND")


# ---- jobs
def test_jobs_listing_filters_sorting_pagination(client):
    page = client.get("/api/jobs", params={"page_size": 5, "sort": "title"}).json()
    assert page["total"] == 24 and page["pages"] == 5 and len(page["items"]) == 5
    assert [j["title"] for j in page["items"]] == sorted(j["title"] for j in page["items"])
    last = client.get("/api/jobs", params={"page_size": 5, "page": 5}).json()
    assert len(last["items"]) == 4
    assert client.get("/api/jobs", params={"q": "dashboards"}).json()["total"] >= 2
    assert all("Python" in j["skills"] for j in client.get("/api/jobs", params={"skill": "Python"}).json()["items"])
    assert client.get("/api/jobs", params={"category": "data analyst"}).json()["total"] >= 1
    assert client.post("/api/jobs/search", json={"q": "mobile", "sort": "-title"}).json()["total"] >= 2
    is_error(client.get("/api/jobs", params={"sort": "description; DROP TABLE jobs"}), 400, "INVALID_SORT")
    is_error(client.get("/api/jobs", params={"page_size": 1000}), 422, "VALIDATION_ERROR")


def test_static_job_routes_win_over_dynamic_ones(client):
    assert "categories" in client.get("/api/jobs/categories").json()
    assert "locations" in client.get("/api/jobs/locations").json()
    assert client.get("/api/jobs/1").json()["title"] == "Data Analyst"
    is_error(client.get("/api/jobs/999999"), 404, "NOT_FOUND")
    similar = client.get("/api/jobs/1/similar", params={"top_n": 3}).json()
    assert len(similar["similar"]) == 3 and similar["cluster"]["keywords"]


# ---- recommendations, gap, simulator
def test_recommendations_and_compare(client):
    hybrid = client.post("/api/recommendations", json={"text": DEMO, "top_n": 5}).json()
    assert hybrid["method_used"] == "hybrid" and hybrid["weights"] == {"skill_coverage": 0.4, "tfidf": 0.6}
    assert hybrid["jobs"][0]["title"] == "Data Analyst"
    job = hybrid["jobs"][0]
    assert job["match_pct"] == pytest.approx(0.4 * job["skill_pct"] + 0.6 * job["text_pct"], abs=0.02)
    filtered = client.post("/api/recommendations", json={"text": DEMO, "filters": {"category": "Mobile Developer"}}).json()
    assert filtered["jobs"] and all(j["category"] == "Mobile Developer" for j in filtered["jobs"])
    edited = client.post("/api/recommendations", json={"text": DEMO, "skills": ["Figma", "Prototyping", "UX Research"]}).json()
    assert edited["jobs"][0]["title"] == "UI Designer"                # skills edited in the frontend are respected
    compare = client.post("/api/recommendations/compare", json={"text": DEMO, "top_n": 5}).json()
    assert set(compare["methods"]) == {"tfidf", "hybrid", "semantic"}
    assert compare["methods"]["semantic"]["method_used"] == "hybrid"   # optional model not installed in tests


def after_formula(client, job_id, added):
    """The same score, calculated here from the two parts of the formula."""
    from app.services import job_matcher as m
    index, skills = m.get_index(), m.candidate_skills(DEMO, added)
    scores = m.score_all(index, DEMO, skills, "hybrid", added)
    i = index.row(job_id)
    return pytest.approx(40 * scores["skill"][i] + 60 * scores["text"][i], abs=0.02)


def test_mandatory_demo_scenario(client):
    """Python + Excel + Power BI vs Data Analyst (Python, SQL, Excel, Power BI): 75% -> add SQL -> 100%."""
    before = next(j for j in client.post("/api/analyze", json={"text": DEMO}).json()["jobs"] if j["title"] == "Data Analyst")
    assert sorted(before["required"]) == ["Excel", "Power BI", "Python", "SQL"]
    assert before["coverage_pct"] == 75 and before["missing"] == ["SQL"]

    gap = client.post("/api/skills/gap", json={"text": DEMO, "job_id": before["id"]}).json()
    assert gap["coverage_pct"] == 75 and gap["missing_skills"] == ["SQL"]
    assert sorted(gap["matched_skills"]) == ["Excel", "Power BI", "Python"]

    sim = client.post("/api/recommendations/simulate", json={"text": DEMO, "job_id": before["id"], "add_skills": ["SQL"]}).json()
    assert sim["original_coverage_pct"] == 75 and sim["simulated_coverage_pct"] == 100
    assert sim["newly_matched_skills"] == ["SQL"] and sim["remaining_missing_skills"] == []
    assert sim["original_match_pct"] == before["match_pct"]
    # the new score is recalculated by the engine, not hard-coded
    assert after_formula(client, before["id"], ["SQL"]) == sim["simulated_match_pct"]
    assert sim["improvement_points"] == pytest.approx(sim["simulated_match_pct"] - sim["original_match_pct"], abs=0.01)
    assert sim["improvement_points"] > 0

    after = next(j for j in client.post("/api/analyze", json={"text": DEMO + " Also SQL."}).json()["jobs"] if j["title"] == "Data Analyst")
    assert after["coverage_pct"] == 100 and after["missing"] == [] and after["match_pct"] > before["match_pct"]
    # the simulation did not change anything for the original text
    assert next(j for j in client.post("/api/analyze", json={"text": DEMO}).json()["jobs"] if j["title"] == "Data Analyst") == before


def test_simulator_compares_several_skills(client):
    sim = client.post("/api/recommendations/simulate",
                      json={"text": "Python", "job_id": "4", "add_skills": ["SQL", "Statistics", "Figma", "python"]}).json()
    assert sim["added_skills"] == ["SQL", "Statistics", "Figma"]        # Python is already in the resume
    by_skill = {row["skill"]: row for row in sim["per_skill"]}
    assert by_skill["SQL"]["improvement_points"] > by_skill["Figma"]["improvement_points"]
    assert by_skill["Figma"]["required_by_job"] is False
    assert "guarantee" in sim["disclaimer"]
    is_error(client.post("/api/recommendations/simulate", json={"text": "Python", "job_id": "nope", "add_skills": ["SQL"]}),
             404, "NOT_FOUND")
    is_error(client.post("/api/recommendations/simulate", json={"text": "Python", "job_id": "1", "add_skills": []}),
             422, "VALIDATION_ERROR")


def test_skill_endpoints(client):
    listing = client.get("/api/skills").json()
    assert listing["total"] >= 300 and len(listing["categories"]) >= 22
    assert client.get("/api/skills", params={"q": "power bi"}).json()["skills"][0]["aliases"] == ["PowerBI"]
    extracted = client.post("/api/skills/extract", json={"text": "JS, sklearn and no Docker"}).json()
    assert [s["name"] for s in extracted["skills"]] == ["JavaScript", "Scikit-learn"] and extracted["negated"] == ["Docker"]
    priority = client.post("/api/skills/priority", json={"text": DEMO, "top_n": 10, "target_role": "Data Analyst"}).json()
    rows = priority["priorities"]
    assert rows[0]["skill"] == "SQL" and rows[0]["rank"] == 1
    assert rows[0]["jobs_requiring"] >= 2 and rows[0]["jobs_considered"] == 10
    assert [r["priority_score"] for r in rows] == sorted((r["priority_score"] for r in rows), reverse=True)
    from_list = client.post("/api/skills/gap", json={"skills": ["Python", "SQL"], "job_id": "1"}).json()
    assert from_list["coverage_pct"] == 50 and from_list["additional_skills"] == []


# ---- roadmap
def test_roadmap_generation_and_progress(client):
    roadmap = client.post("/api/roadmap/generate", json={"text": DEMO, "target_role": "Data Scientist"}).json()
    sequence = [step["skill"] for step in roadmap["learning_sequence"]]
    assert "Python" not in sequence and "Python" in roadmap["skills_already_demonstrated"]   # skips known skills
    for step in roadmap["learning_sequence"]:                         # prerequisites always come first
        assert all(sequence.index(p) < sequence.index(step["skill"]) for p in step["missing_prerequisites"])
    assert {"beginner", "intermediate", "advanced", "project"} == {m["level"] for m in roadmap["milestones"]}
    assert roadmap["estimated_total_hours"] > 0 and "http" not in str(roadmap).lower()
    other = client.post("/api/roadmap/generate", json={"text": DEMO + " SQL, Pandas, NumPy, Statistics",
                                                       "target_role": "Data Scientist", "save": False}).json()
    other_sequence = [step["skill"] for step in other["learning_sequence"]]
    assert other["id"] is None and other_sequence != sequence          # depends on the user's skills
    assert {"SQL", "Pandas", "NumPy", "Statistics"} <= set(sequence)
    assert not {"SQL", "Pandas", "NumPy", "Statistics"} & set(other_sequence)

    milestone = roadmap["milestones"][0]["id"]
    patched = client.patch(f"/api/roadmap/milestones/{milestone}", json={"completed": True}).json()
    assert patched["milestone"]["completed"] is True and patched["progress"]["completed"] == 1
    loaded = client.get(f"/api/roadmap/{roadmap['id']}").json()
    assert loaded["progress"]["percent"] > 0 and loaded["milestones"][0]["completed_at"]
    is_error(client.get("/api/roadmap/99999"), 404, "NOT_FOUND")
    is_error(client.patch("/api/roadmap/milestones/99999", json={"completed": True}), 404, "NOT_FOUND")


# ---- database: saved jobs, applications, resumes, settings
def test_saved_jobs(client):
    saved = client.post("/api/saved-jobs", json={"job_id": "1", "note": "apply this week"})
    assert saved.status_code == 201 and saved.json()["job"]["title"] == "Data Analyst"
    is_error(client.post("/api/saved-jobs", json={"job_id": "1"}), 409, "ALREADY_SAVED")
    is_error(client.post("/api/saved-jobs", json={"job_id": "nope"}), 404, "NOT_FOUND")
    assert client.get("/api/saved-jobs").json()["total"] == 1
    assert client.delete(f"/api/saved-jobs/{saved.json()['id']}").json()["deleted"] is True
    assert client.get("/api/saved-jobs").json()["total"] == 0


def test_application_tracker(client):
    created = client.post("/api/applications", json={"job_id": "1"}).json()
    assert created["status"] == "Saved" and created["job_title"] == "Data Analyst" and len(created["history"]) == 1
    for status in ("Applied", "Interview", "Offered"):
        updated = client.patch(f"/api/applications/{created['id']}", json={"status": status, "note": "moved"}).json()
    assert updated["status"] == "Offered" and [h["status"] for h in updated["history"]] == ["Saved", "Applied", "Interview", "Offered"]
    manual = client.post("/api/applications", json={"job_title": "Analyst", "company": "Demo Co", "status": "Rejected"}).json()
    is_error(client.patch(f"/api/applications/{manual['id']}", json={"status": "Hired"}), 422, "VALIDATION_ERROR")
    is_error(client.post("/api/applications", json={}), 400, "MISSING_JOB")
    assert client.get("/api/applications", params={"status": "Rejected"}).json()["total"] == 1
    assert client.get("/api/applications", params={"q": "demo co", "sort": "job_title"}).json()["items"][0]["id"] == manual["id"]
    stats = client.get("/api/analytics/applications").json()
    assert stats["by_status"]["Offered"] == 1 and stats["by_status"]["Rejected"] == 1 and stats["response_rate_pct"] == 100
    for row in (created, manual):
        assert client.delete(f"/api/applications/{row['id']}").json()["deleted"] is True
    is_error(client.delete(f"/api/applications/{created['id']}"), 404, "NOT_FOUND")


def test_resume_crud_versions_and_history(client):
    assert client.post("/api/analyze", json={"text": STUDENT}).status_code == 200
    assert client.get("/api/resumes").json()["total"] == 0              # analysis alone stores nothing
    created = client.post("/api/resumes", json={"title": "Student CV", "text": DEMO})
    assert created.status_code == 201
    resume_id = created.json()["id"]
    updated = client.put(f"/api/resumes/{resume_id}", json={"text": DEMO + " SQL too.", "title": "Student CV v2"}).json()
    assert updated["title"] == "Student CV v2" and "SQL" in updated["structured"]["technical_skills"]
    versions = client.get(f"/api/resumes/{resume_id}/versions").json()["versions"]
    assert [v["version"] for v in versions] == [1, 2] and "SQL" not in versions[0]["text"]
    builder = client.post("/api/resumes", json={"title": "Built", "structured": {
        "name": "Demo Person", "technical_skills": ["Python", "SQL"], "projects": [{"name": "App", "description": "Built an app"}]}}).json()
    assert "Demo Person" in builder["text"] and "Projects" in builder["text"]
    assert client.get("/api/resumes", params={"q": "student", "sort": "title"}).json()["total"] == 1

    first = client.post("/api/analyze", json={"resume_id": resume_id}).json()
    assert first["saved_to_history"] is True
    history = client.get("/api/analytics/history").json()
    assert history["count"] == 1 and history["items"][0]["resume_title"] == "Student CV v2"
    dashboard = client.get("/api/analytics/dashboard").json()
    assert dashboard["resumes"] == 2 and dashboard["latest_analysis"]["score"] == first["score"]
    assert client.get("/api/analytics/skills", params={"top": 5}).json()["resume_skill_count"] >= 2

    for rid in (resume_id, builder["id"]):
        assert client.delete(f"/api/resumes/{rid}").json()["deleted"] is True
    is_error(client.get(f"/api/resumes/{resume_id}"), 404, "NOT_FOUND")
    assert client.get("/api/analytics/history").json()["count"] == 0     # deleting a resume deletes its history
    is_error(client.post("/api/resumes", json={"title": "Empty"}), 400, "EMPTY_TEXT")
    is_error(client.post("/api/analyze", json={"resume_id": 424242}), 404, "NOT_FOUND")


def test_settings(client):
    assert client.get("/api/settings").json()["matching_method"] == "hybrid"
    updated = client.put("/api/settings", json={"theme": "dark", "top_n": 10, "target_role": "Data Analyst", "name": "Demo"}).json()
    assert (updated["theme"], updated["top_n"], updated["name"]) == ("dark", 10, "Demo")
    assert client.get("/api/settings").json()["target_role"] == "Data Analyst"
    is_error(client.put("/api/settings", json={"theme": "neon"}), 422, "VALIDATION_ERROR")
    client.put("/api/settings", json={"theme": "light", "top_n": 25})


# ---- AI writing: fallback behaviour
def test_ai_uses_local_templates_without_key_or_consent(client):
    summary = client.post("/api/ai/summary", json={"text": STUDENT, "target_role": "Data Analyst"}).json()
    assert summary["generated_by"] == "local_template" and "consent" in summary["fallback_reason"].lower()
    assert "Data Intern" in summary["text"] and "Docker" not in summary["text"]
    letter = client.post("/api/ai/cover-letter", json={"text": STUDENT, "job_id": "1", "consent_external_ai": True, "save": True}).json()
    assert letter["generated_by"] == "local_template" and "GEMINI_API_KEY" in letter["fallback_reason"] and letter["id"]
    assert "Data Analyst" in letter["text"] and "Ayesha Malik" in letter["text"]
    assert "SQL" not in letter["text"]                                  # a skill the candidate lacks is never added
    bullets = client.post("/api/ai/improve-bullets", json={"bullets": ["responsible for managing weekly reports"]}).json()
    assert bullets["bullets"][0]["improved"] == "Managed weekly reports." and bullets["bullets"][0]["notes"]
    tailored = client.post("/api/ai/tailor-resume", json={"text": DEMO, "job_id": "1"}).json()
    assert tailored["missing_skills_not_added"] == ["SQL"] and "SQL" not in tailored["suggested_skill_order"]
    is_error(client.post("/api/ai/cover-letter", json={"text": DEMO}), 400, "MISSING_JOB")


def test_ai_gemini_path_and_failure_fallback(client, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-real")
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, prompt=json["contents"][0]["parts"][0]["text"])
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "AI summary."}]}}]},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    body = {"text": STUDENT, "consent_external_ai": True}
    result = client.post("/api/ai/summary", json=body).json()
    assert result == {"text": "AI summary.", "generated_by": "generative_ai", "model": settings.gemini_model, "fallback_reason": None}
    assert "ayesha.malik@example.com" not in sent["prompt"] and "1234567" not in sent["prompt"]   # identifiers removed
    assert "test-key-not-real" not in str(result)
    # without consent the service is not called even though a key exists
    sent.clear()
    assert client.post("/api/ai/summary", json={"text": STUDENT}).json()["generated_by"] == "local_template" and not sent

    def rate_limited(url, **_):
        return httpx.Response(429, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", rate_limited)
    limited = client.post("/api/ai/summary", json=body).json()
    assert limited["generated_by"] == "local_template" and "rate limit" in limited["fallback_reason"]

    def offline(*_, **__):
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(httpx, "post", offline)
    down = client.post("/api/ai/cover-letter", json={**body, "job_id": "1"}).json()
    assert down["generated_by"] == "local_template" and "unavailable" in down["fallback_reason"]


# ---- React frontend compatibility (workspace, custom jobs, pinned jobs, error detail, static UI)
ROLE = {"id": "custom-robotics-1", "title": "Robotics Engineer", "company": "Example Labs", "location": "Remote",
        "description": "Build robot software with ROS and Python.", "skills": ["ROS", "python", "C++"]}


def test_workspace_round_trip_and_validation(client):
    assert client.get("/api/workspace").json() == {"saved": [], "records": {}, "custom": []}
    data = {"saved": ["1"], "records": {"1": {"stage": "Interview", "note": "call on Monday", "date": "2026-12-28"}},
            "custom": [ROLE]}
    assert client.put("/api/workspace", json=data).json() == {"saved": True}
    assert client.get("/api/workspace").json() == data
    is_error(client.put("/api/workspace", json={"records": {"1": {"stage": "Hired"}}}), 422, "VALIDATION_ERROR")
    client.put("/api/workspace", json={}).raise_for_status()
    assert client.get("/api/workspace").json() == {"saved": [], "records": {}, "custom": []}


def test_custom_job_is_scored_with_the_same_formula(client):
    report = client.post("/api/analyze", json={"text": "Robotics student. Skills: ROS, Python.", "custom": [ROLE]}).json()
    job = next(j for j in report["jobs"] if j["id"] == ROLE["id"])
    assert job["required"] == ["ROS", "Python", "C++"]              # known skills are canonicalised
    assert job["matched"] == ["ROS", "Python"] and job["missing"] == ["C++"]   # unknown skill found by word search
    assert job["coverage_pct"] == pytest.approx(66.67, abs=0.01)
    expected = settings.w_skill * job["skill_pct"] + settings.w_tfidf * job["text_pct"]
    assert job["match_pct"] == pytest.approx(expected, abs=0.02)
    assert report["jobs"] == sorted(report["jobs"], key=lambda j: -j["match_pct"])
    assert "ROS" not in client.post("/api/analyze", json={"text": "ROS and Python"}).json()["skills"]   # no global state


def test_bookmarked_jobs_are_always_returned(client):
    text = "Frontend developer. Skills: React, JavaScript, HTML, CSS."
    top = [j["id"] for j in client.post("/api/analyze", json={"text": text, "top_n": 3}).json()["jobs"]]
    outside = next(str(i) for i in range(1, 25) if str(i) not in top)
    assert outside in [j["id"] for j in client.post("/api/analyze", json={"text": text, "top_n": 3, "include_ids": [outside]}).json()["jobs"]]
    client.put("/api/workspace", json={"saved": [outside]}).raise_for_status()
    jobs = client.post("/api/analyze", json={"text": text, "top_n": 3}).json()["jobs"]
    client.put("/api/workspace", json={}).raise_for_status()
    assert len(jobs) == 4 and outside in [j["id"] for j in jobs]


def test_errors_also_carry_detail_for_the_frontend(client):
    body = client.post("/api/extract", content=b"", headers={"X-Filename": "empty.txt"}).json()
    assert body["detail"] == body["error"] and body["code"] == "EMPTY_FILE"


def test_frontend_is_served_when_present(client):
    if not (settings.frontend_dist / "index.html").exists():
        pytest.skip("frontend/dist is not next to the backend")
    page = client.get("/")
    assert page.status_code == 200 and "CareerPilot" in page.text
    assert client.get("/api/health").json() == {"status": "ok"} and client.get("/docs").status_code == 200
    is_error(client.get("/api/does-not-exist"), 404, "NOT_FOUND")

def test_custom_job_aliases_do_not_double_count_skills(client):
    role = dict(ROLE, skills=["python", "Python", "ROS", "ros", "C++"])
    report = client.post("/api/analyze", json={"text": "Robotics student. Skills: ROS, Python.", "custom": [role]}).json()
    job = next(j for j in report["jobs"] if j["id"] == role["id"])
    assert job["required"] == ["Python", "ROS", "C++"]
    assert job["matched"] == ["Python", "ROS"]
    assert job["coverage_pct"] == pytest.approx(66.67, abs=0.01)
def test_local_cover_letter_uses_tone_and_avoids_unverified_claims(client):
    data = {"text": "Name: Fictional Student\nSkills: Python\nEducation: BS AI", "job_title": "Designer", "job_description": "Figma", "consent_external_ai": False}
    formal = client.post("/api/ai/cover-letter", json={**data, "tone":"formal"}).json()
    friendly = client.post("/api/ai/cover-letter", json={**data, "tone":"friendly"}).json()
    assert formal["generated_by"] == "local_template"
    assert "Please accept" in formal["text"] and "would love" in friendly["text"]
    assert "match the requirements" not in formal["text"]
    assert "hold / am pursuing" not in formal["text"]
def test_live_source_snapshot_survives_workspace_and_no_required_skills(client):
    """Saved live listing keeps provider links and metadata; empty inferred skills is permitted."""
    original = client.get("/api/workspace").json()
    role = {"id": "custom-live-test123", "title": "Example Developer", "company": "Example Org",
            "location": "Worldwide", "country": None, "description": "Build software tools.",
            "skills": [], "source": "Example public source", "source_url": "https://example.com/feed",
            "application_url": "https://example.com/jobs/123", "published_at": "2026-12-25T10:00:00Z",
            "fetched_at": "2026-12-26T00:00:00Z", "kind": "employment", "eligible_locations": ["Worldwide"],
            "salary_min": 30000, "salary_max": 50000, "currency": "USD", "salary_period": "annual"}
    try:
        stored = {"saved": [role["id"]], "records": {}, "custom": [role]}
        assert client.put("/api/workspace", json=stored).status_code == 200
        saved = client.get("/api/workspace").json()["custom"][0]
        assert saved["application_url"] == role["application_url"] and saved["kind"] == "employment"
        row = client.get("/api/workspace/jobs").json()["jobs"][0]
        assert row["source"] == role["source"] and row["published_at"] == role["published_at"]
        assert row["application_url"] == role["application_url"] and row["required"] == []
        report = client.post("/api/analyze", json={"text": STUDENT, "custom": [role]}).json()
        result = next(j for j in report["jobs"] if j["id"] == role["id"])
        assert result["source"] == role["source"] and result["application_url"] == role["application_url"]
        assert result["no_required_skills"] is True and result["match_pct"] >= 0
        bad = dict(role, application_url="javascript:alert(1)")
        assert client.put("/api/workspace", json={**stored, "custom": [bad]}).status_code == 422
        bad = dict(role, application_url="https://secret:password@example.com")
        assert client.put("/api/workspace", json={**stored, "custom": [bad]}).status_code == 422
    finally:
        client.put("/api/workspace", json=original)
