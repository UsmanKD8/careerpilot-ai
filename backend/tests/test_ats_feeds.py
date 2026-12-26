"""ATS provider tests: completely synthetic, no network or candidate data."""
from app.services import ats_feeds as a


def test_unconfigured_and_bad_tokens_never_network(monkeypatch):
    monkeypatch.delenv("CAREERPILOT_GREENHOUSE_BOARDS", raising=False)
    monkeypatch.setenv("CAREERPILOT_LEVER_SITES", "https://evil.example,../bad,x?foo=y")
    monkeypatch.setattr(a, "_read_json", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("network")))
    assert a.fetch_greenhouse()[1]["status"] == "not_applicable"
    assert a.fetch_lever()[1]["status"] == "unavailable"


def test_greenhouse_normalization_filters_and_source_link(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_GREENHOUSE_BOARDS", "employer")
    calls = []
    def fetch(url, params, timeout):
        calls.append((url, params))
        return {"jobs": [
            {"id": 1, "internal_job_id": 2, "title": "Junior Python Developer", "location": {"name": "Karachi, Pakistan"},
             "absolute_url": "https://boards.greenhouse.io/employer/jobs/1", "content": "&lt;p&gt;Build APIs.&lt;/p&gt;",
             "updated_at": "2026-12-25T12:00:00Z", "metadata": [{"name": "Employment Type", "value": "Full-time"}]},
            {"id": 2, "internal_job_id": None, "title": "Python Developer", "location": {"name": "Pakistan"},
             "absolute_url": "https://boards.greenhouse.io/employer/jobs/2", "content": "prospect"},
            {"id": 3, "title": "Python Developer", "location": {"name": "Remote"},
             "absolute_url": "https://boards.greenhouse.io/employer/jobs/3"},
        ], "meta": {"total": 3}}
    monkeypatch.setattr(a, "_read_json", fetch)
    jobs, status = a.fetch_greenhouse("Python Developer", "Pakistan", "employment", "full_time", "entry")
    assert status["status"] == "ok" and status["fetched_count"] == 3 and status["eligible_count"] == 1
    assert jobs[0]["country"] == "Pakistan" and jobs[0]["published_at"] is None
    assert jobs[0]["description"] == "Build APIs." and jobs[0]["remote"] is None
    assert jobs[0]["application_url"] == jobs[0]["source_url"]
    assert calls == [("https://boards-api.greenhouse.io/v1/boards/employer/jobs", {"content": "true"})]


def test_lever_eu_contract_pagination_and_conflicting_remote_country(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_LEVER_SITES", "eu:example")
    calls = []
    def fetch(url, params, timeout):
        calls.append((url, params))
        return [{
            "id": "example-uuid", "text": "Senior Python Developer", "country": "PK",
            "categories": {"location": "Karachi", "allLocations": ["Karachi"], "commitment": "Contract"},
            "workplaceType": "remote", "descriptionPlain": "Build APIs.",
            "lists": [{"text": "Requirements", "content": "<li>Python</li>"}],
            "hostedUrl": "https://jobs.eu.lever.co/example/example-uuid",
            "applyUrl": "https://jobs.eu.lever.co/example/example-uuid/apply",
            "salaryRange": {"min": 100, "max": 200, "currency": "USD", "interval": "hour"}
        }]
    monkeypatch.setattr(a, "_read_json", fetch)
    jobs, status = a.fetch_lever("Python Developer", "Pakistan", "freelance", "contract", "mid-senior", True)
    assert status["status"] == "ok" and jobs[0]["kind"] == "freelance"
    assert jobs[0]["country"] == "Pakistan" and jobs[0]["salary_min"] == 100
    assert "Requirements Python" in jobs[0]["description"]
    assert jobs[0]["published_at"] is None
    assert calls == [("https://api.eu.lever.co/v0/postings/example", {"mode":"json", "skip": 0, "limit": 50})]
    assert not a.fetch_lever(country="Canada", kind="freelance")[0]
    assert not a.fetch_lever(country="Pakistan", kind="employment")[0]


def test_board_cap_and_partial_failure(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_LEVER_SITES", "a,b,c,d")
    def fetch(url, params, timeout):
        if url.endswith("/b"):
            raise ValueError("fixture fail")
        return []
    monkeypatch.setattr(a, "_read_json", fetch)
    jobs, status = a.fetch_lever()
    assert not jobs
    assert status["status"] == "partial" and status["truncated"] is True
    assert "2/3" in status["message"]


def test_unsafe_links_and_expired_post_excluded(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_GREENHOUSE_BOARDS", "fixture")
    monkeypatch.setattr(a, "_read_json", lambda *_: {"jobs": [
        {"id": "bad", "title": "Python", "absolute_url": "javascript:alert(1)"},
        {"id": "cred", "title": "Python", "absolute_url": "https://secret:password@evil.example/job"},
        {"id": "past", "title": "Python", "absolute_url": "https://boards.greenhouse.io/fixture/jobs/past", "application_deadline": "2020-01-01T00:00:00Z"},
    ]})
    assert a.fetch_greenhouse()[0] == []


def test_smartrecruiters_public_only_safe_detail_requests(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_SMARTRECRUITERS_COMPANIES", "example")
    calls = []
    row = {"id": "123", "name": "Senior Python Developer", "company": {"name": "Example Inc"},
           "typeOfEmployment": {"label": "Contract"}, "experienceLevel": {"label": "Senior"},
           "location": {"city": "Karachi", "country": "pk", "remote": True},
           "releasedDate": "2026-12-25T00:00:00Z", "ref": "https://evil.invalid/private"}
    def fetch(url, params, timeout):
        calls.append((url, params))
        if url.endswith("/postings"):
            return {"content": [row, dict(row, id="../malicious"), dict(row, id="321", location={"country": "US", "remote": True})], "totalFound": 3}
        return {"id": "123", "active": True, "postingUrl": "https://jobs.smartrecruiters.com/example/123-python",
                "applyUrl": "https://jobs.smartrecruiters.com/example/123-python?oga=true",
                "jobAd": {"sections": {"jobDescription": {"text": "<p>Build APIs</p>"}, "qualifications": {"text": "<p>Python</p>"}}}}
    monkeypatch.setattr(a, "_read_json", fetch)
    jobs, status = a.fetch_smartrecruiters("Python Developer", "Pakistan", "freelance", "contract", "mid-senior", True)
    assert len(jobs) == 1 and status["status"] == "ok" and status["fetched_count"] == 3
    assert jobs[0]["description"] == "Build APIs Python" and jobs[0]["country"] == "Pakistan"
    assert jobs[0]["source_url"] == "https://jobs.smartrecruiters.com/example/123-python"
    assert jobs[0]["application_url"].endswith("?oga=true")
    assert calls == [
        ("https://api.smartrecruiters.com/v1/companies/example/postings", {"destination": "PUBLIC", "limit": 50, "offset": 0, "country": "pk"}),
        ("https://api.smartrecruiters.com/v1/companies/example/postings/123", {})
    ]


def test_smartrecruiters_config_details_cap_and_failure(monkeypatch):
    monkeypatch.delenv("CAREERPILOT_SMARTRECRUITERS_COMPANIES", raising=False)
    assert a.fetch_smartrecruiters()[1]["status"] == "not_applicable"
    monkeypatch.setenv("CAREERPILOT_SMARTRECRUITERS_COMPANIES", "company")
    row = {"name": "Developer", "location": {"country": "US"}}
    count = 0
    def fetch(url, params, timeout):
        nonlocal count
        if url.endswith("/postings"):
            return {"content": [dict(row, id=str(i)) for i in range(14)], "totalFound": 100}
        count += 1
        # Prevent stale/unpublished/hostile URLs from becoming current listings.
        if url.endswith("/1"):
            raise ValueError("fixture failed")
        return {"active": False, "postingUrl": "https://jobs.smartrecruiters.com/company/x"}
    monkeypatch.setattr(a, "_read_json", fetch)
    jobs, status = a.fetch_smartrecruiters()
    assert not jobs and count == 12
    assert status["status"] == "partial" and status["truncated"]


def test_smartrecruiters_asks_the_provider_for_the_country(monkeypatch):
    from app.services import ats_feeds
    asked = []
    monkeypatch.setenv("CAREERPILOT_SMARTRECRUITERS_COMPANIES", "ExampleCo")
    monkeypatch.setattr(ats_feeds, "_read_json", lambda url, params, timeout: asked.append(params) or {"content": [], "totalFound": 0})
    ats_feeds.fetch_smartrecruiters(country="Pakistan")
    ats_feeds.fetch_smartrecruiters()
    assert asked[0]["country"] == "pk" and "country" not in asked[1]


def test_greenhouse_uses_an_office_named_after_a_country():
    from datetime import datetime, timezone
    from app.services import ats_feeds
    row = {"id": 1, "internal_job_id": 2, "title": "Engineer", "location": {"name": "Hybrid - Lahore"}, "content": "Build",
           "absolute_url": "https://boards.greenhouse.io/x/jobs/1", "offices": [{"name": "Pakistan", "location": None}, {"name": "CA"}]}
    job = ats_feeds._greenhouse(row, "x", datetime.now(timezone.utc))
    assert job["eligible_locations"] == ["Pakistan"]
