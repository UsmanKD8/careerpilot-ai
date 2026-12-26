from app.services import wwr_jobs


def make_feed(*items):
    return ("<rss version='2.0'><channel>" + "".join(items) + "</channel></rss>").encode("utf-8")


def item(title="Example: Senior Python Developer", region="Anywhere in the World", country="",
         role_type="Full-Time", slug="example", expires="Thu, 21 Jan 2099 18:58:07 +0000"):
    return f"""<item><title>{title}</title><region>{region}</region><country>{country}</country>
    <type>{role_type}</type><skills>Python, and SQL</skills><category>Programming</category>
    <description><![CDATA[<p>Build software.</p><script>do not show</script>]]></description>
    <pubDate>Tue, 22 Dec 2026 18:58:07 +0000</pubDate>
    <expires_at>{expires}</expires_at>
    <guid>https://weworkremotely.com/remote-jobs/{slug}</guid>
    <link>https://weworkremotely.com/remote-jobs/{slug}?utm_source=rss</link></item>"""


def test_strict_country_and_explicit_metadata(monkeypatch):
    monkeypatch.setattr(wwr_jobs, "_download_feed", lambda: make_feed(
        item(slug="world"), item(country="🇺🇸 United States of America", slug="us"),
        item(region="Asia Only", slug="asia"), item(region="", slug="unknown"),
        item(slug="expired", expires="Tue, 01 Jan 2000 00:00:00 +0000"),
        item(role_type="Contract", slug="contract"), item(slug="world")))
    jobs, status = wwr_jobs.fetch_wwr("Python Developer", "Pakistan", "employment", None, "mid-senior")
    assert len(jobs) == 2 and status["fetched_count"] == 7 and status["eligible_count"] == 2
    assert status["truncated"] is True and status["status"] == "ok"
    assert jobs[0]["eligible_locations"] == ["Worldwide"]
    assert jobs[1]["eligible_locations"] == ["Asia Only"]
    assert jobs[0]["company"] == "Example" and jobs[0]["title"] == "Senior Python Developer"
    assert jobs[0]["description"] == "Build software."
    assert jobs[0]["application_url"].endswith("?utm_source=rss")
    assert jobs[0]["required"] == ["Python", "SQL"]
    assert jobs[0]["id"].startswith("custom-live-") and jobs[0]["salary_min"] is None
    repeat, _ = wwr_jobs.fetch_wwr("Python Developer", "Pakistan", "employment", None, "mid-senior")
    assert repeat[0]["id"] == jobs[0]["id"]


def test_explicit_flag_list_and_contract(monkeypatch):
    only = item(country="🇨🇦 Canada and 🇺🇸 United States of America", role_type="Contract")
    monkeypatch.setattr(wwr_jobs, "_download_feed", lambda: make_feed(only))
    assert wwr_jobs.fetch_wwr("Python", "Pakistan", "freelance", None, None)[0] == []
    jobs, status = wwr_jobs.fetch_wwr("Python", "Canada", "freelance", "contract", None)
    assert len(jobs) == 1 and jobs[0]["kind"] == "freelance"
    assert jobs[0]["eligible_locations"] == ["Canada", "United States"]


def test_malformed_or_unsafe_feed(monkeypatch):
    monkeypatch.setattr(wwr_jobs, "_download_feed", lambda: b'<!DOCTYPE root [<!ENTITY x "bad">]><rss/>')
    rows, status = wwr_jobs.fetch_wwr("", "", "employment", None, None)
    assert rows == [] and status["status"] == "unavailable" and status["fetched_at"] is None
