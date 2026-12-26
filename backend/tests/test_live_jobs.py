"""Deterministic live-feed adapter tests: no network or real personal data."""
import copy
from datetime import datetime, timezone

import pytest

from app.services import live_jobs as live


H = {
    "title": "Python Developer", "companyName": "Example Company", "employmentType": "Full Time",
    "seniority": ["Entry-level"], "locationRestrictions": ["Pakistan", "India"],
    "timezoneRestrictions": [5, 5.5], "description": "<p>Python, SQL, Docker.</p><script>secret()</script>",
    "guid": "https://himalayas.app/companies/example/jobs/python",
    "applicationLink": "https://himalayas.app/companies/example/jobs/python?utm_source=api",
    "pubDate": 1798214400, "expiryDate": 4102444800, "minSalary": 5000, "maxSalary": 5500,
    "salaryPeriod": "monthly", "currency": "USD",
}
J = {
    "id": 1432, "jobTitle": "Python Developer", "companyName": "Example Labs",
    "jobTypeSlugs": ["contract"], "jobLevelSlugs": ["junior"], "jobGeo": "APAC",
    "jobDescription": "<p>Python, SQL</p>", "url": "https://jobicy.com/jobs/example",
    "pubDate": "2026-12-25T00:00:00+00:00", "expiryDate": "2090-01-01T00:00:00+00:00",
}


@pytest.fixture(autouse=True)
def clean_cache(monkeypatch):
    live._cache.clear()
    monkeypatch.setattr(live, "providers", lambda: [(live.fetch_himalayas,"Himalayas",live.HIMALAYAS_DOC,True),
                                                  (live.fetch_jobicy,"Jobicy",live.JOBICY_DOC,True)])
    yield
    live._cache.clear()


def test_himalayas_strict_country_expiry_stable_id_and_safe_urls():
    normalize=lambda raw: live.normalize_himalayas(raw,"Python Developer","Pakistan","employment",None,None)
    row = normalize(H)
    assert row["id"] == normalize(H)["id"] and row["id"].startswith("custom-live-")
    assert row["application_url"] == H["applicationLink"]  # preserve attribution link unchanged
    assert row["location"] == "Pakistan, India"
    assert row["country"] is None and row["timezone_restrictions"] == [5, 5.5]
    assert "secret" not in row["description"] and "<p>" not in row["description"]
    assert row["salary_min"] == 5000
    assert normalize(dict(H, locationRestrictions=["United States"])) is None
    assert normalize(dict(H, locationRestrictions=None)) is None
    assert normalize(dict(H, expiryDate=1)) is None
    assert normalize(dict(H, applicationLink="https://himalayas.app@evil.example/jobs/1")) is None
    assert normalize(dict(H, applicationLink="javascript:alert(1)")) is None
    assert normalize(dict(H, locationRestrictions=[]))["eligible_locations"] == ["Worldwide"]


def test_jobicy_contract_and_country_applied_region():
    row = live.normalize_jobicy(J,"Python","Pakistan","freelance",None,"entry","apac")
    assert row["kind"] == "freelance" and row["country"] is None
    assert "APAC" in row["eligibility_note"]
    assert live.normalize_jobicy(J,"Python","Pakistan","freelance",None,"entry","") is None
    assert live.normalize_jobicy(dict(J, jobGeo="USA"),"Python","Pakistan","freelance",None,None,"apac") is None
    assert live.normalize_jobicy(J,"Python","Pakistan","employment",None,None,"apac") is None
    assert live.normalize_jobicy(dict(J, jobTypeSlugs=["full-time","contract"]),"Python","Pakistan","employment",None,None,"apac")["kind"] == "employment"


def test_provider_pagination_partial_failure_cache_and_local_only_score(client, monkeypatch):
    requests = []
    def fake(url,params):
        requests.append((url,copy.deepcopy(params)))
        if url == live.HIMALAYAS:
            return {"jobs":[H],"totalCount":55} # duplicate across two bounded pages
        raise live.FeedError("Rate limited; wait before retrying.")
    monkeypatch.setattr(live,"request_json",fake)
    payload={"title":"Python Developer","country":"Pakistan","text":"SYNTHETIC_PRIVATE_CV_TEXT Python and SQL",
             "page_size":1}
    response=client.post("/api/live-jobs/search",json=payload)
    assert response.status_code==200
    body=response.json()
    assert body["total_results"]==1 and body["partial"] and not body["has_more"]
    assert body["jobs"][0]["match_pct"] is not None and "Python" in body["jobs"][0]["matched"]
    statuses={x["name"]:x for x in body["providers"]}
    assert statuses["Himalayas"]["truncated"] and statuses["Himalayas"]["fetched_count"]==2
    assert statuses["Himalayas"]["provider_total_count"]==55
    assert statuses["Jobicy"]["status"]=="unavailable"
    assert len(requests)==3
    assert "SYNTHETIC_PRIVATE_CV_TEXT" not in str(requests) and "text" not in str(requests)
    # Different CV is never a cache key or a provider parameter.
    response=client.post("/api/live-jobs/search",json=dict(payload,text="Docker")).json()
    assert len(requests)==3
    assert response["providers"][0]["status"]=="cached"
    assert response["jobs"][0]["matched"]==["Docker"]
    without=client.post("/api/live-jobs/search",json=dict(payload,text=None)).json()
    assert without["jobs"][0]["match_pct"] is None


def test_remote_false_skips_only_remote_feeds(client,monkeypatch):
    def on_site(*args, remote=None):
        base=live.normalize_himalayas(H,"Python Developer","Pakistan","employment",None,None)
        return [dict(base,remote=False),dict(base,id="unknown",remote=None)],live.status("Onsite","https://example.com/docs",
                fetched_at=datetime.now(timezone.utc).isoformat(),fetched_count=2)
    monkeypatch.setattr(live,"providers",lambda:[(live.fetch_himalayas,"Himalayas",live.HIMALAYAS_DOC,True),
                                                (on_site,"Onsite","https://example.com/docs",False)])
    response=client.post("/api/live-jobs/search",json={"title":"Python Developer","remote":False})
    assert response.status_code==200
    body=response.json()
    assert body["total_results"]==1 and body["jobs"][0]["remote"] is False
    assert body["providers"][0]["status"]=="not_applicable"
    assert body["providers"][1]["eligible_count"]==1


def test_page_after_empty_results(client,monkeypatch):
    def empty(url,params):
        return {"jobs":[],"totalCount":0,"nextCursor":None}
    monkeypatch.setattr(live,"request_json",empty)
    body=client.post("/api/live-jobs/search",json={"title":"Nobody","country":"Pakistan","page":2}).json()
    assert body["total_results"]==0 and body["jobs"]==[] and not body["has_more"]
    assert not body["partial"]
    assert client.post("/api/live-jobs/search",json={"page":0}).status_code==422


def test_dedupe_keeps_meaningful_query_ids_and_strips_tracking_only():
    row=live.normalize_himalayas(H,"Python Developer","Pakistan","employment",None,None)
    a=dict(row,id="custom-live-a",source_url="https://himalayas.app/job?id=1&utm_source=feed")
    b=dict(row,id="custom-live-b",source_url="https://himalayas.app/job?id=2&utm_source=feed")
    same=dict(row,id="custom-live-c",source_url="https://himalayas.app/job?utm_source=new&id=1")
    assert [j["id"] for j in live.dedupe([a,b,same])] == ["custom-live-a","custom-live-b"]


def test_dedupe_keeps_a_listing_without_a_separate_apply_link():
    from app.services.live_jobs import dedupe
    row = {"id": "1", "title": "Dev", "company": "A", "location": "Lahore", "source": "Jooble",
           "source_url": "https://pk.jooble.org/jdp/1", "application_url": None}
    assert dedupe([row]) == [row]
    assert dedupe([dict(row, application_url="http://unsafe.test/1")]) == []
