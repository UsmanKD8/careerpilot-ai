"""Synthetic tests for the regional Arbeitnow provider."""
from app.services import arbeitnow_feed as a


def test_regional_locations_types_and_no_unknown_country_claim(monkeypatch):
    def fetch(endpoint, params, timeout):
        assert params == {"page": 1}
        if endpoint == a.EU_URL:
            return {"data": [
                {"slug": "one", "company_name": "Example", "title": "Junior Python Developer", "description": "&lt;p&gt;Python&lt;/p&gt;",
                 "remote": False, "url": "https://www.arbeitnow.com/jobs/one", "location": "Hamburg", "job_types": ["Vollzeit", "Berufseinstieg"], "created_at": 1798224941},
                {"slug": "two", "title": "Python Developer", "remote": True, "location": "Remote",
                 "url": "https://www.arbeitnow.com/jobs/two", "job_types": ["Freelance"]},
            ], "links": {"next": "https://www.arbeitnow.com/api/job-board-api?page=2"}}
        return {"data": [
            {"slug": "three", "title": "Python Developer", "remote": False, "location": "London",
             "url": "https://www.arbeitnow.co.uk/jobs/three", "job_types": ["full-time"]}
        ], "links": {"next": None}}
    monkeypatch.setattr(a, "_read_json", fetch)
    jobs, status = a.fetch_arbeitnow("Python Developer", "Germany", "employment", "full_time", "entry", False)
    assert status["fetched_count"] == 3 and status["eligible_count"] == 1 and status["truncated"]
    assert jobs[0]["country"] == "Germany" and jobs[0]["published_at"] and jobs[0]["description"] == "Python"
    assert a.fetch_arbeitnow(country="United Kingdom")[0][0]["country"] == "United Kingdom"
    assert not a.fetch_arbeitnow(country="Pakistan", kind="freelance")[0]
    assert len(a.fetch_arbeitnow(kind="freelance")[0]) == 1


def test_partial_and_dedup(monkeypatch):
    def fetch(endpoint, *_):
        if endpoint == a.UK_URL:
            raise ValueError("fixture unavailable")
        item = {"slug": "x", "title": "Developer", "url": "https://www.arbeitnow.com/jobs/x", "location":"Berlin"}
        return {"data": [item, item], "links": {"next": None}}
    monkeypatch.setattr(a, "_read_json", fetch)
    jobs, status = a.fetch_arbeitnow()
    assert status["status"] == "partial" and status["fetched_count"] == 2
    assert len(jobs) == 1 and jobs[0]["source"] == "Arbeitnow"
