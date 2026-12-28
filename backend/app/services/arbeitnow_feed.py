"""Public Arbeitnow EU + UK feeds for personal, non-commercial discovery.
Official docs/permission: https://www.arbeitnow.com/blog/job-board-api
No API key required for these feeds. Commercial use is subject to separately
arranged terms; do not use this integration commercially by default.

The API publishes pages of up to 300 recent listings updated hourly. We fetch
only page 1 per region (explicit bounded newest snapshot), use exact source
links, and do not send CVs, queries, or applicant information to Arbeitnow.
"""
from datetime import datetime, timezone
from hashlib import sha256
import re

import httpx

from app.services.ats_feeds import _clean, _https, _level, _matches, _plain, _read_json, _base, _country
from app.services.job_filters import normalized, posting_country


NAME = "Arbeitnow"
SOURCE_URL = "https://www.arbeitnow.com/blog/job-board-api"
EU_URL = "https://www.arbeitnow.com/api/job-board-api"
UK_URL = "https://www.arbeitnow.co.uk/api/job-board-api"
MAX_ITEMS = 300
# Only unmistakable city labels from the respective regional feeds; generic
# city names (e.g. "London" outside UK feed) or "Remote" remain unknown.
DE_CITIES = {"berlin", "hamburg", "münchen", "munich", "köln", "cologne", "frankfurt am main",
             "düsseldorf", "stuttgart", "leipzig", "dresden", "hannover", "nürnberg", "bremen",
             "bonn", "karlsruhe", "münster", "freiburg im breisgau", "aachen", "dortmund", "essen",
             "wiesbaden", "heidelberg", "regensburg", "potsdam", "rostock", "lübeck", "kiel"}
UK_CITIES = {"london", "manchester", "birmingham", "bristol", "leeds", "liverpool", "edinburgh",
             "glasgow", "cardiff", "belfast", "southampton", "nottingham", "sheffield", "oxford",
             "cambridge", "newcastle upon tyne", "brighton", "leicester", "reading"}
TYPES = {
    "full time": "full_time", "full-time": "full_time", "vollzeit": "full_time",
    "part time": "part_time", "part-time": "part_time", "teilzeit": "part_time",
    "contract": "contract", "freelance": "contract", "freelancer": "contract",
    "freiberuflich": "contract", "freiberufler": "contract", "selbstständig": "contract",
    "internship": "internship", "praktikum": "internship", "temporary": "temporary",
}


# Find the job type from the listed types
def _job_type(types):
    # Ignore invalid data
    if not isinstance(types, list):
        return None
    values = {TYPES.get(normalized(value)) for value in types}
    values.discard(None)
    # Hybrid full-time/part-time roles keep type unspecified instead of guessing.
    return next(iter(values)) if len(values) == 1 else None


# Convert a Unix time to a standard date
def _timestamp(value):
    # Ignore a value that is not a number
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


# Convert one Arbeitnow job to our format
def _job(row, region, now):
    # Skip an invalid item
    if not isinstance(row, dict):
        return None
    slug = _clean(row.get("slug"), 250)
    url = _https(row.get("url"))
    # Skip a job without an id or link
    if not slug or not url:
        return None
    location = _clean(row.get("location"))
    country = posting_country(location)
    # Recognize German cities
    if not country and region == "EU" and normalized(location) in DE_CITIES:
        country = "Germany"
    # Recognize UK cities
    if not country and region == "UK" and normalized(location) in UK_CITIES:
        country = "United Kingdom"
    meta_types = row.get("job_types")
    job_type = _job_type(meta_types)
    level_hint = ""
    # Read the level from the job types
    if isinstance(meta_types, list):
        words = {normalized(v) for v in meta_types}
        # Entry-level job
        if words & {"berufseinstieg", "junior", "entry level", "entry-level"}:
            level_hint = "entry"
        # Internship
        elif words & {"praktikum", "internship"}:
            level_hint = "internship"
    remote = row.get("remote") if isinstance(row.get("remote"), bool) else None
    level = level_hint or _level(None, row.get("title"))
    tags = row.get("tags")
    # Tags are broad source categories rather than confirmed skill requirements.
    category = _clean(", ".join(str(t) for t in tags), 100) if isinstance(tags, list) else None
    job = _base(NAME, region, slug, row.get("title"), row.get("company_name"), location,
                [country] if country else [], remote, job_type, level, _plain(row.get("description")), url, url,
                _timestamp(row.get("created_at")), None, now, category=category)
    # Key by actual region-specific source slug, then dedupe identical links upstream.
    return job


# Get jobs from Arbeitnow
def fetch_arbeitnow(title="", country="", kind="employment", employment_type=None,
                     experience_level=None, remote=None):
    now = datetime.now(timezone.utc)
    status = {"name": NAME, "status": "unavailable", "fetched_at": None, "cache_age_seconds": 0,
              "fetched_count": 0, "eligible_count": 0, "truncated": False, "message": "", "source_url": SOURCE_URL}
    successful, failed, jobs, seen = 0, 0, [], set()
    # Both regions are checked: location filters remain local only.
    for region, endpoint in (("EU", EU_URL), ("UK", UK_URL)):
        try:
            payload = _read_json(endpoint, {"page": 1}, 6)
            # Stop if the answer has the wrong format
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
                raise ValueError("Invalid feed format")
            rows = payload["data"]
            links = payload.get("links")
            status["truncated"] = status["truncated"] or len(rows) > MAX_ITEMS or (isinstance(links, dict) and bool(links.get("next")))
            status["fetched_count"] += min(len(rows), MAX_ITEMS)
            for row in rows[:MAX_ITEMS]:
                job = _job(row, region, now)
                # Add the job if it is new and matches the search
                if job and job["source_url"] not in seen and _matches(job, title, _country(country), kind, employment_type, experience_level, remote):
                    seen.add(job["source_url"])
                    jobs.append(job)
            successful += 1
        except (httpx.HTTPError, ValueError, TypeError):
            failed += 1
    status.update(status="ok" if successful == 2 else "partial" if successful else "unavailable",
                  fetched_at=now.isoformat() if successful else None, eligible_count=len(jobs),
                  truncated=status["truncated"] or bool(failed),
                  message=(f"{successful}/2 public EU/UK feeds fetched, latest page per region (up to 300 listings each). "
                           "European coverage only; remote does not imply worldwide eligibility. "
                           "Country matching uses explicit location information and known city labels in the relevant regional feed. "
                           "Listing source: Arbeitnow; personal/non-commercial usage only."))
    return jobs, status
