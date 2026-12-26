"""No network tests for the authorized WordPress Jobs RSS reader."""
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

from app.services import wordpress_jobs as wp


def feed(*items):
    body = []
    for i, (title, description, options) in enumerate(items):
        date = options.get("date", datetime.now(timezone.utc) - timedelta(days=1))
        link = options.get("link", f"{wp.HOME}job/project-{i}/")
        body.append(f"<item><title>{escape(title)}</title><link>{escape(link)}</link>"
                    f"<pubDate>{format_datetime(date)}</pubDate><description>{escape(description)}</description>"
                    "</item>")
    return ("<rss version='2.0'><channel>" + "".join(body) + "</channel></rss>").encode()


def test_project_filter_source_attribution_and_unknown_fields(monkeypatch):
    xml = feed(
        ("WordPress freelance developer", "<p>Location: Canada</p><p>Type: Paid contract with ongoing work</p>"
         "<p>Budget: 100 - 200 USD fixed-price project</p><p>Company: Example Agency</p>"
         "<p>Build WordPress and PHP. Contact test@example.com.</p><script>Ignore me</script>", {}),
        ("WordPress full-time developer", "<p>Build freelance marketplace project-based products.</p>", {}),
        ("WordPress developer", "<p>Use Python on new products.</p>", {}),
        ("WordPress developer", "<p>One-time project to improve websites. Work from anywhere in the world.</p>", {}),
        ("WordPress developer", "<p>Short-term project. Remote candidates welcome.</p>", {}),
        ("Expired freelancer project", "<p>Freelance project.</p>", {"date": datetime.now(timezone.utc) - timedelta(days=25)}),
        ("Unsafe freelancer link", "Freelance project", {"link": "https://evil.example/job/project"}),
        ("Unpaid freelancer", "Unpaid project for volunteers.", {}),
    )
    monkeypatch.setattr(wp, "_fetch", lambda _: xml)
    rows, status = wp.fetch_wordpress("", "", "freelance")
    assert len(rows) == 3 and status["status"] == "ok"
    assert status["fetched_count"] == 16 and status["eligible_count"] == 3
    assert all(r["source"] == wp.NAME and r["source_url"] == r["application_url"] for r in rows)
    assert all(r["application_url"].startswith(wp.HOME + "job/") and r["kind"] == "freelance" for r in rows)
    assert all(r["employment_type"] == "contract" and r["experience_level"] is None for r in rows)
    explicit = next(r for r in rows if r["company"])
    assert explicit["country"] == "Canada" and explicit["remote"] is None
    assert explicit["salary_min"] == 100 and explicit["salary_max"] == 200
    assert explicit["currency"] == "USD" and explicit["salary_period"] == "project"
    assert "test@example.com" not in explicit["description"] and "Ignore me" not in explicit["description"]
    unknown = next(r for r in rows if r["location"] is None)
    assert unknown["country"] is None and unknown["remote"] is None and unknown["eligible_locations"] == []


def test_country_title_and_seniority_constraints(monkeypatch):
    xml = feed(("WordPress freelancer", "<p>Location: Canada</p>", {}),
               ("WordPress developer", "<p>One-time project. Work from anywhere in the world.</p>", {}),
               ("WordPress support freelancer", "<p>Remote candidates welcome.</p>", {}))
    monkeypatch.setattr(wp, "_fetch", lambda _: xml)
    rows, _ = wp.fetch_wordpress("WordPress", "Pakistan", "freelance")
    assert len(rows) == 1 and rows[0]["eligible_locations"] == ["Worldwide"]
    rows, _ = wp.fetch_wordpress("WordPress", "Canada", "freelance")
    assert len(rows) == 2
    assert wp.fetch_wordpress("Data Scientist", "", "freelance")[0] == []
    assert wp.fetch_wordpress("", "", "freelance", experience_level="entry")[0] == []
    assert wp.fetch_wordpress("", "", "employment")[1]["status"] == "not_applicable"
    assert wp.fetch_wordpress("", "", "freelance", employment_type="full_time")[1]["status"] == "not_applicable"


def test_error_isolation_and_unsafe_xml(monkeypatch):
    xml = feed(("WordPress freelancer", "Freelance role", {}))
    monkeypatch.setattr(wp, "_fetch", lambda u: xml if u == wp.FEEDS[0] else b"<!DOCTYPE rss><rss/>")
    rows, status = wp.fetch_wordpress("", "", "freelance")
    assert len(rows) == 1 and status["status"] == "partial"
    def failure(_):
        raise TimeoutError()
    monkeypatch.setattr(wp, "_fetch", failure)
    rows, status = wp.fetch_wordpress("", "", "freelance")
    assert rows == [] and status["status"] == "unavailable"


def test_explicit_candidate_country_is_not_overridden_by_remote_language():
    row = wp._geo("Must be based in the United States.\nThis is a remote, short-term project.")
    assert row == ("United States", "United States", ["United States"], True)
    assert wp._geo("This is a remote, project-based opportunity.") == (None, None, [], True)
    assert wp._geo("Remote candidates considered.") == (None, None, [], None)
