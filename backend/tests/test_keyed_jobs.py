"""Deterministic adapter tests: fake keys, mocked HTTP only."""
import pytest

from app.services import keyed_jobs as jobs


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    for code, _ in jobs.JOOBLE_MARKETS.values():
        monkeypatch.delenv(f"CAREERPILOT_JOOBLE_KEY_{code}", raising=False)
    monkeypatch.delenv("CAREERPILOT_USAJOBS_KEY", raising=False)
    monkeypatch.delenv("CAREERPILOT_USAJOBS_EMAIL", raising=False)
    monkeypatch.setattr(jobs, "_send", lambda *args, **kwargs: pytest.fail("Unexpected network request"))


def test_unconfigured_is_inactive():
    for fn, country in ((jobs.fetch_jooble, "Pakistan"), (jobs.fetch_usajobs, "United States")):
        rows, meta = fn("Python", country)
        assert rows == [] and meta["status"] == "not_applicable"


def test_jooble_regional_key_and_bounded_result(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_JOOBLE_KEY_PK", "fake-pk")
    def mock(url, **kw):
        assert url == "https://pk.jooble.org/api/fake-pk"
        assert kw["payload"] == {"keywords": "Python", "location": "Pakistan", "page": 1, "ResultOnPage": 25, "companysearch": False}
        return {"totalCount": 100, "jobs": [
            {"id": 1, "title":"Python Developer", "type":"Full-time", "location":"Karachi", "company":"Example", "snippet":"<p>Python and SQL</p><script>ignored</script>", "updated":"2026-12-25T04:00:00Z", "link":"https://pk.jooble.org/jdp/1"},
            {"id": 2, "title":"Python Developer", "type":"Full-time", "link":"https://evil.test/jdp/2"},
            {"id": 3, "title":"Other Job", "type":"Full-time", "link":"https://pk.jooble.org/jdp/3"},
            {"id": 4, "title":"Python Contract Developer", "type":"Contract", "link":"https://pk.jooble.org/jdp/4"},
        ]}
    monkeypatch.setattr(jobs, "_send", mock)
    rows, meta = jobs.fetch_jooble("Python", "Pakistan")
    assert len(rows) == 1 and rows[0]["country"] == "Pakistan"
    assert rows[0]["remote"] is None and rows[0]["date_kind"] == "updated"
    assert rows[0]["application_url"] is None and rows[0]["source_url"] == "https://pk.jooble.org/jdp/1"
    assert "ignored" not in rows[0]["description"]
    assert meta["truncated"] and meta["provider_total_count"] == 100
    assert meta["fetched_count"] == 4 and meta["eligible_count"] == 1
    rows, _ = jobs.fetch_jooble("Python", "Pakistan", "freelance")
    assert len(rows) == 1 and rows[0]["kind"] == "freelance"


def test_jooble_does_not_send_pk_key_to_other_market(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_JOOBLE_KEY_PK", "fake-pk")
    rows, meta = jobs.fetch_jooble("Python", "United Kingdom")
    assert rows == [] and meta["status"] == "not_applicable"


def test_jooble_unknown_metadata_not_inferred(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_JOOBLE_KEY_PK", "fake-pk")
    assert jobs.fetch_jooble("Python", "Pakistan", experience_level="entry")[0] == []
    assert jobs.fetch_jooble("Python", "Pakistan", remote=True)[0] == []


def test_usajobs_public_filters_and_actual_eligibility(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_USAJOBS_KEY", "fake-key")
    monkeypatch.setenv("CAREERPILOT_USAJOBS_EMAIL", "test@example.test")
    def item(key, country="United States", expires="2090-01-01T00:00:00Z", url="https://www.usajobs.gov/job/123"):
        return {"MatchedObjectId":key,"MatchedObjectDescriptor":{
            "PositionTitle":"Python Developer","PositionURI":url,
            "ApplyURI":["https://www.usajobs.gov/job/123?PostingChannelID=RESTAPI"],
            "PositionLocation":[{"CountryCode":country}],
            "PositionLocationDisplay":"US city","OrganizationName":"Example Agency",
            "PositionSchedule":[{"Name":"Full Time"}],"QualificationSummary":"Python skills",
            "PositionRemuneration":[{"MinimumRange":"40000","MaximumRange":"60000","RateIntervalCode":"PA"}],
            "PublicationStartDate":"2026-12-01T00:00:00Z","ApplicationCloseDate":expires,
            "UserArea":{"Details":{"WhoMayApply":{"Name":"United States Citizens"}}}
        }}
    def mock(url, **kw):
        assert url == jobs.USAJOBS_ENDPOINT
        assert kw["params"]["WhoMayApply"] == "Public"
        assert kw["params"]["PositionTitle"] == "Python"
        assert kw["params"]["PositionScheduleTypeCode"] == "1"
        assert kw["params"]["RemoteIndicator"] == "True"
        assert kw["headers"]["Authorization-Key"] == "fake-key"
        assert kw["headers"]["User-Agent"] == "test@example.test"
        return {"SearchResult":{"SearchResultCountAll":4,"SearchResultItems":[item("1"),item("2","Germany"),item("3",expires="2000-01-01T00:00:00Z"),item("4",url="https://unsafe.test/job/123")]}}
    monkeypatch.setattr(jobs,"_send",mock)
    rows, meta = jobs.fetch_usajobs("Python","United States",employment_type="full_time",remote=True)
    assert len(rows)==1 and rows[0]["remote"] is True
    assert rows[0]["country"]=="United States" and rows[0]["salary_min"]==40000
    assert rows[0]["salary_period"]=="year" and rows[0]["currency"]=="USD"
    assert "United States Citizens" in rows[0]["eligibility_note"]
    assert meta["provider_total_count"]==4 and meta["eligible_count"]==1


def test_usajobs_outside_supported_scope(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_USAJOBS_KEY","fake")
    monkeypatch.setenv("CAREERPILOT_USAJOBS_EMAIL","test@example.test")
    assert jobs.fetch_usajobs("Python","Pakistan")[0] == []
    assert jobs.fetch_usajobs("Python","United States","freelance")[0] == []


def test_errors_do_not_leak_secrets(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_JOOBLE_KEY_PK", "fake-secret")
    def fail(*a,**kw): raise RuntimeError("https://pk.jooble.org/api/fake-secret")
    monkeypatch.setattr(jobs,"_send",fail)
    rows, meta=jobs.fetch_jooble("Python","Pakistan")
    assert rows==[] and meta["status"]=="unavailable"
    assert "fake-secret" not in str(meta)



def test_jooble_key_pasted_with_its_address(monkeypatch):
    from app.services import keyed_jobs
    uuid, asked = "01234567-89ab-cdef-0123-456789abcdef", []
    monkeypatch.setenv("CAREERPILOT_JOOBLE_KEY_PK", f"https://jooble.org/api/{uuid} ")
    monkeypatch.setattr(keyed_jobs, "_send", lambda url, **k: asked.append(url) or {"jobs": [], "totalCount": 0})
    keyed_jobs.fetch_jooble("developer", "Pakistan")
    assert asked == [f"https://pk.jooble.org/api/{uuid}"]
