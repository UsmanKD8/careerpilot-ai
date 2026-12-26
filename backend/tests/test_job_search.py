"""Search regression tests: geography, title, unknowns, and saved roles."""
from app.services.job_filters import matches_job, posting_country


def test_posting_country_is_conservative():
    assert posting_country("New York, NY") == "United States"
    assert posting_country("Austin, Texas Metropolitan Area") == "United States"
    assert posting_country("London, England, United Kingdom") == "United Kingdom"
    assert posting_country("Karachi, Pakistan") == "Pakistan"
    assert posting_country("Germany") == "Germany"
    assert posting_country("NAMER") is None
    assert posting_country("Remote") is None
    assert posting_country(None) is None


def test_filter_predicate_keeps_unknowns_out_of_strict_filters():
    role = dict(title="Junior Python Developer", location="Boston, MA", country="United States",
                category="Python Developer", experience_level="entry", employment_type="full_time", remote=None)
    assert matches_job(role, dict(country="USA", title="Python developer", location="boston",
                                  experience_level="entry", employment_type="full_time"))
    assert not matches_job(role, dict(country="Canada"))
    assert not matches_job(role, dict(title="Senior Python Developer"))
    assert not matches_job(role, dict(title="Java"))  # no substring match
    assert not matches_job(role, dict(remote=True))
    assert not matches_job(role, dict(remote=False))
    assert matches_job(dict(role, remote=False), dict(remote=False))
    assert matches_job(dict(role, remote=True), dict(remote=True))


def test_country_facet_counts_and_empty_search(client):
    response = client.get("/api/jobs/facets")
    assert response.status_code == 200
    facets = response.json()
    assert facets["total_jobs"] == 24
    assert facets["unknown_country"] == 24
    assert sum(facets["remote"].values()) == 24
    report = client.post("/api/analyze", json={"text": "Python", "filters": {"country": "Pakistan"}}).json()
    assert report["candidate_jobs"] == 0 and report["jobs"] == []


def test_dataset_title_filter_applied_before_top_n(client):
    response = client.post("/api/analyze", json={"text": "Python, SQL, Excel", "top_n": 1,
                                                 "filters": {"title": "Mobile Developer"}})
    assert response.status_code == 200
    body = response.json()
    assert body["candidate_jobs"] >= 1
    assert len(body["jobs"]) == 1
    assert body["jobs"][0]["matches_filters"] and body["jobs"][0]["is_recommendation"]
    assert body["jobs"][0]["title"] == "Mobile Developer"


def test_pinned_roles_returned_but_not_recommended_outside_filters(client):
    body = client.post("/api/analyze", json={"text": "Python, SQL, Excel", "filters": {"country": "Pakistan"},
                                             "include_ids": ["1"]}).json()
    assert body["candidate_jobs"] == 0
    assert len(body["jobs"]) == 1
    assert body["jobs"][0]["id"] == "1"
    assert not body["jobs"][0]["matches_filters"] and not body["jobs"][0]["is_recommendation"]
    # Within filter but outside top-N remains available for saved/tracked view only.
    body = client.post("/api/analyze", json={"text": "Python, SQL, Excel", "top_n": 1,
                                             "include_ids": ["24"]}).json()
    outside = next(j for j in body["jobs"] if j["id"] == "24")
    assert outside["matches_filters"] and not outside["is_recommendation"]


def test_custom_roles_match_only_eligible_search_and_are_preserved(client):
    roles = [
        dict(id="custom-pakistan", title="Python Developer", company="Example", location="Karachi, Pakistan",
             description="Build software", skills=["Python"], remote=True, experience_level="entry",
             employment_type="full_time"),
        dict(id="custom-unknown", title="Python Developer", company="Example", location="Remote",
             description="Build software", skills=["Python"]),
    ]
    body = client.post("/api/analyze", json={"text": "Python", "custom": roles,
                      "filters": {"country": "Pakistan", "remote": True, "experience_level": "entry",
                                  "title": "Python Developer"}}).json()
    assert body["candidate_jobs"] == 0
    assert body["candidate_custom_jobs"] == 1
    results = {j["id"]: j for j in body["jobs"]}
    assert results["custom-pakistan"]["country"] == "Pakistan"
    assert results["custom-pakistan"]["matches_filters"] and results["custom-pakistan"]["is_recommendation"]
    assert not results["custom-unknown"]["matches_filters"] and not results["custom-unknown"]["is_recommendation"]
 

def test_browse_endpoints_share_country_title_filters(client):
    # The sample has no locations, so country-constrained searches are empty.
    for response in (client.get("/api/jobs", params={"country": "Pakistan"}),
                     client.post("/api/jobs/search", json={"country": "Pakistan"})):
        assert response.status_code == 200
        assert response.json()["total"] == 0
    response = client.get("/api/jobs", params={"title": "Mobile Developer"})
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["title"] == "Mobile Developer"


def test_workspace_jobs_without_resume(client):
    # A dataset entry, tracked role, stale bookmark, and an unbookmarked custom role.
    workspace = client.get("/api/workspace").json()
    data = {"saved": ["1", "stale-id"], "records": {"2": {"stage": "Applied", "note": "", "date": ""}},
            "custom": [{"id": "custom-local", "title": "Python developer", "company": "Example",
                        "location": "Karachi, Pakistan", "description": "Build apps", "skills": ["Python"],
                        "remote": True}]}
    try:
        client.put("/api/workspace", json=data).raise_for_status()
        response = client.get("/api/workspace/jobs")
        assert response.status_code == 200
        body = response.json()
        assert body["missing_ids"] == ["stale-id"]
        assert [j["id"] for j in body["jobs"]] == ["1", "2", "custom-local"]
        by_id = {j["id"]: j for j in body["jobs"]}
        assert by_id["1"]["title"] == "Data Analyst"
        assert set(by_id["1"]["required"]) == {"Python", "SQL", "Excel", "Power BI"}
        assert by_id["custom-local"]["country"] == "Pakistan" and by_id["custom-local"]["remote"] is True
        assert by_id["custom-local"]["source"] == "custom" and by_id["custom-local"]["cluster"] is None
        assert all("match_pct" not in job for job in body["jobs"])
        assert client.get("/api/workspace").json() == data
    finally:
        client.put("/api/workspace", json=workspace).raise_for_status()


def test_compare_methods_respects_search_filters(client):
    response = client.post("/api/recommendations/compare", json={"text": "Python, Java, Kotlin", "top_n": 5,
                                                               "filters": {"title": "Mobile Developer"}})
    assert response.status_code == 200
    body = response.json()
    for method in body["methods"].values():
        assert method["candidate_jobs"] == 1
        assert [j["title"] for j in method["jobs"]] == ["Mobile Developer"]
    assert set(body["overlap_in_top_n"].values()) == {1}
    assert set(body["overlap_denominators"].values()) == {1}
    # No matching posting must not produce spurious overlap or a division by zero.
    body = client.post("/api/recommendations/compare", json={"text": "Python", "top_n": 5,
                         "filters": {"country": "Japan"}}).json()
    assert all(method["candidate_jobs"] == 0 and method["jobs"] == [] for method in body["methods"].values())
    assert set(body["overlap_in_top_n"].values()) == {0}
    assert set(body["overlap_denominators"].values()) == {0}
