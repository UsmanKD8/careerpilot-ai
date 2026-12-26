"""A user-supplied skill must never change the shared NLP vocabulary."""
from app.services.skill_extractor import SkillExtractor, get_extractor
from app.utils.dataset import load_jobs


def test_dataset_only_registration(tmp_path, monkeypatch):
    extractor = SkillExtractor({"Languages": {"Python": ["py"]}})
    unknown = "NebulaFlux Framework"
    assert extractor.canonical(" PY ") == "Python"
    assert extractor.canonical(unknown) == unknown
    assert extractor.names(unknown) == []
    monkeypatch.setattr("app.utils.dataset.get_extractor", lambda: extractor)
    csv = tmp_path / "jobs.csv"
    csv.write_text("id,title,description,skills\n1,Developer,Develop applications,py|NebulaFlux Framework\n", encoding="utf-8")
    frame = load_jobs(csv)
    assert frame.iloc[0].required == ["Python", unknown]
    assert extractor.names("Used nebulaflux framework and Python") == [unknown, "Python"]
    assert extractor.category[unknown] == "Other"


def test_hypothetical_requests_do_not_pollute_analysis(client):
    unknown = "NebulaFlux Framework"
    text = f"Candidate with Python. Worked with {unknown}."
    before = client.post("/api/analyze", json={"text": text}).json()
    assert unknown not in before["skills"]
    vocabulary = dict(get_extractor().forms)
    simulated = client.post("/api/recommendations/simulate", json={
        "text": "Candidate with Python", "job_id": "1", "add_skills": [unknown]
    })
    simulated.raise_for_status()
    assert simulated.json()["added_skills"] == [unknown]
    explicit = client.post("/api/recommendations", json={"text": "Python developer", "skills": [unknown]})
    explicit.raise_for_status()
    assert explicit.json()["skills"] == [unknown]
    plan = client.post("/api/roadmap/generate", json={
        "text": "Python developer", "target_role": "Developer", "missing_skills": [unknown], "save": False
    })
    plan.raise_for_status()
    assert any(step["skill"] == unknown for step in plan.json()["learning_sequence"])
    after = client.post("/api/analyze", json={"text": text}).json()
    assert after["skills"] == before["skills"]
    assert after["score"] == before["score"]
    assert after["jobs"] == before["jobs"]
    assert get_extractor().forms == vocabulary


def test_unknown_custom_skill_still_matches_only_whole_words(client):
    unknown = "NebulaFlux"
    role = {"id": "custom-isolation-test", "title": "Developer", "skills": [unknown, "Python"]}
    def match(text):
        response = client.post("/api/analyze", json={"text": text, "custom": [role]})
        response.raise_for_status()
        return next(j for j in response.json()["jobs"] if j["id"] == role["id"])
    assert match("Worked with NebulaFlux and Python")["matched"] == [unknown, "Python"]
    assert match("Worked with UltraNebulaFlux and Python")["matched"] == ["Python"]
    assert unknown not in get_extractor().names(unknown)
