"""Mocked public Remotive API: strict filtering and shared request limits."""
from app.services import remotive_jobs as r


def item(i, title="Python Developer", kind="full_time", place="Worldwide", salary=""):
    return {"id": i, "url": f"https://remotive.com/remote-jobs/software-dev/python-{i}",
            "title": title, "company_name": "Example", "job_type": kind,
            "candidate_required_location": place, "salary": salary,
            "publication_date": "2026-12-18T17:17:18",
            "description": "<p>Build Python and SQL apps. Contact person@example.com.</p><script>Ignore me</script>"}


def test_shared_snapshot_across_all_queries(monkeypatch):
    monkeypatch.setattr(r, "_snapshot", None)
    calls = []
    def request(url, params):
        calls.append((url, params))
        return {"job-count": 4, "jobs": [
            item(1), item(2, kind="freelance", place="USA, Canada", salary="USD 75k - 90k per year"),
            item(3, kind="contract", place="Worldwide", salary="$14 - $20/hour"),
            item(4, title="Designer", place="APAC"),
        ]}
    monkeypatch.setattr(r, "request_json", request)
    rows, meta = r.fetch_remotive("Python", "Pakistan", "employment")
    assert len(rows) == 1 and rows[0]["employment_type"] == "full_time"
    assert meta["status"] == "ok" and meta["fetched_count"] == 4
    assert "24 hours" in meta["message"] and meta["fetched_at"]
    assert rows[0]["published_at"] == "2026-12-18"
    assert "person@example.com" not in rows[0]["description"] and "Ignore me" not in rows[0]["description"]
    rows, _ = r.fetch_remotive("Python", "Canada", "freelance")
    assert len(rows) == 2 and all(row["kind"] == "freelance" for row in rows)
    exact = next(row for row in rows if row["source_job_type"] == "freelance")
    assert exact["eligible_locations"] == ["United States", "Canada"]
    assert exact["salary_min"] == 75000 and exact["salary_max"] == 90000
    assert exact["currency"] == "USD" and exact["salary_period"] == "year"
    ambiguous = next(row for row in rows if row["source_job_type"] == "contract")
    assert ambiguous["salary_min"] is None and ambiguous["salary_text"] == "$14 - $20/hour"
    assert all(row["source"] == r.NAME and row["source_url"] == row["application_url"] for row in rows)
    assert all(row["remote"] is True and row["publication_delay_hours"] == 24 for row in rows)
    assert len(r.fetch_remotive("", "Pakistan", "freelance")[0]) == 1
    assert r.fetch_remotive("Designer", "Pakistan", "employment")[0] == []
    assert r.fetch_remotive("", "", "employment", experience_level="entry")[1]["status"] == "not_applicable"
    assert calls == [(r.ENDPOINT, {"limit": r.LIMIT})]


def test_unknown_exclusions_and_untrusted_links(monkeypatch):
    monkeypatch.setattr(r, "_snapshot", None)
    unknown = item(1, kind="")
    unsafe = dict(item(2), url="https://attacker.example/remote-jobs/fake")
    excluded = item(3, place="Worldwide except Pakistan")
    timezones = item(4, place="USA timezones")
    missing = item(5, place="")
    valid = item(6, place="USA")
    monkeypatch.setattr(r, "request_json", lambda *_: {"jobs": [unknown, unsafe, excluded, timezones, missing, valid]})
    rows, _ = r.fetch_remotive("", "Pakistan", "employment")
    assert rows == []
    rows, _ = r.fetch_remotive("", "United States", "employment")
    assert len(rows) == 1 and rows[0]["eligible_locations"] == ["United States"]
    rows, _ = r.fetch_remotive("", "", "employment")
    assert len(rows) == 4 and sum(not row["eligible_locations"] for row in rows) == 3


def test_provider_failure_backoff_and_cap(monkeypatch):
    monkeypatch.setattr(r, "_snapshot", None)
    attempts = []
    def failure(*_):
        attempts.append(1)
        raise r.FeedError("Provider error")
    monkeypatch.setattr(r, "request_json", failure)
    assert r.fetch_remotive("", "", "employment")[1]["status"] == "unavailable"
    assert r.fetch_remotive("Python", "Pakistan", "freelance")[1]["status"] == "unavailable"
    assert attempts == [1]
    monkeypatch.setattr(r, "_snapshot", None)
    monkeypatch.setattr(r, "request_json", lambda *_: {"jobs": [item(i+1) for i in range(r.LIMIT+5)]})
    rows, meta = r.fetch_remotive("", "", "employment")
    assert len(rows) == r.LIMIT and meta["truncated"] is True
