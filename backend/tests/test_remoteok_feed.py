from app.services import remoteok_feed as feed


def job(id="1", position="Senior Python Developer", location="Worldwide", tags=None, **extras):
    return dict(id=id, position=position, company="Example", location=location, tags=tags or ["python"],
                description="<p>Use Python.</p>", url="https://remoteok.com/remote-jobs/example-"+id,
                date="2026-12-24T16:00:22+00:00", salary_min=0, salary_max=0, **extras)


def test_country_filters_and_no_unverified_salary_or_employment_type(monkeypatch):
    monkeypatch.setattr(feed, "_download_feed", lambda: [
        job(), job("2", location="US Only"), job("3", location="Asia"), job("4", location=""),
        job("5", location="All Locations"), job("6", tags=["contract"]), job()])
    jobs, status = feed.fetch_remoteok("Python Developer", "Pakistan", "employment", None, "mid-senior")
    assert status["status"] == "ok" and status["fetched_count"] == 7 and status["eligible_count"] == 2
    assert jobs[0]["eligible_locations"] == ["Worldwide"]
    assert jobs[1]["eligible_locations"] == ["Asia"]
    assert jobs[0]["currency"] is None and jobs[0]["salary_min"] is None
    assert jobs[0]["employment_type"] is None and jobs[0]["expires_at"] is None
    assert jobs[0]["source_url"] == jobs[0]["application_url"]
    assert feed.fetch_remoteok("Python", "Pakistan", "employment", "full_time", None)[0] == []


def test_freelance_requires_explicit_contract(monkeypatch):
    monkeypatch.setattr(feed, "_download_feed", lambda: [
        job(), job("2", tags=["contract"]),
        job("3", position="Contract Python Developer"), job("4", position="Full-time Python Developer")])
    jobs, _ = feed.fetch_remoteok("Python", "Pakistan", "freelance", "contract", None)
    assert len(jobs) == 2 and all(j["employment_type"] == "contract" for j in jobs)
    assert jobs[0]["id"].startswith("custom-live-")
    assert jobs[0]["description"] == "Use Python."


def test_provider_failure(monkeypatch):
    def failure():
        raise ValueError("bad feed")
    monkeypatch.setattr(feed, "_download_feed", failure)
    jobs, status = feed.fetch_remoteok("", "", "employment", None, None)
    assert not jobs and status["status"] == "unavailable" and status["fetched_at"] is None
