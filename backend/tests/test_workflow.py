"""Integration test: one complete user journey through the API."""
from tests.conftest import STUDENT, make_pdf


def test_complete_workflow(client):
    # 1. upload a PDF resume and extract its text
    pdf = make_pdf([line for line in STUDENT.split("\n") if line.strip()])
    text = client.post("/api/extract", content=pdf, headers={"X-Filename": "student.pdf"}).json()["text"]
    assert "Ayesha Malik" in text and "Power BI" in text

    # 2. analyze: score + skills + recommendations
    report = client.post("/api/analyze", json={"text": text, "top_n": 10}).json()
    assert report["score"] >= 70 and {"Python", "Excel", "Power BI"} <= set(report["skills"])
    assert "Docker" in report["negated_skills"] and "Docker" not in report["skills"]
    target = next(job for job in report["jobs"] if job["title"] == "Data Analyst")
    assert target["missing"] == ["SQL"]

    # 3. skill gap -> what-if -> roadmap for that job
    gap = client.post("/api/skills/gap", json={"text": text, "job_id": target["id"]}).json()
    assert gap["missing_skills"] == ["SQL"] and gap["missing_details"][0]["jobs_requiring"] >= 1
    sim = client.post("/api/recommendations/simulate", json={"text": text, "job_id": target["id"], "add_skills": ["SQL"]}).json()
    assert sim["simulated_coverage_pct"] == 100 and sim["simulated_match_pct"] > sim["original_match_pct"]
    roadmap = client.post("/api/roadmap/generate", json={"text": text, "job_id": target["id"]}).json()
    assert roadmap["priority_skills"] == ["SQL"] and roadmap["milestones"][0]["skill"] == "SQL"

    # 4. save the resume (explicit), bookmark the job, track an application, write a cover letter
    resume = client.post("/api/resumes", json={"title": "Workflow CV", "text": text}).json()
    saved = client.post("/api/saved-jobs", json={"job_id": target["id"]}).json()
    application = client.post("/api/applications", json={"job_id": target["id"], "status": "Applied"}).json()
    letter = client.post("/api/ai/cover-letter", json={"resume_id": resume["id"], "job_id": target["id"]}).json()
    assert letter["generated_by"] == "local_template" and "Data Analyst" in letter["text"]
    assert client.post("/api/analyze", json={"resume_id": resume["id"]}).json()["saved_to_history"] is True

    # 5. the dashboard reflects everything, and the data survives a new session (database reload)
    dashboard = client.get("/api/analytics/dashboard").json()
    assert dashboard["resumes"] >= 1 and dashboard["saved_jobs"] >= 1
    assert dashboard["applications_by_status"]["Applied"] >= 1 and dashboard["latest_analysis"]["top_job_title"]
    from app.database import SessionLocal
    from app.models import Resume
    with SessionLocal() as db:
        assert db.get(Resume, resume["id"]).title == "Workflow CV"

    # 6. clean up: delete everything the user created
    assert client.delete(f"/api/saved-jobs/{saved['id']}").json()["deleted"]
    assert client.delete(f"/api/applications/{application['id']}").json()["deleted"]
    assert client.delete(f"/api/resumes/{resume['id']}").json()["deleted"]
    assert client.get("/api/resumes").json()["total"] == 0
