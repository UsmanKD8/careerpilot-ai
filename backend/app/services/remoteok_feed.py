"""Remote OK documented public JSON feed (https://remoteok.com/faq).

Always attribute Remote OK and link to its original listing. No authenticated
endpoint, scraping, personal data, or external application action is used.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit

import httpx

from app.services.job_filters import normalized, title_matches
from app.services.wwr_jobs import REGION_COUNTRIES, _country, _level, _plain

FEED_URL = "https://remoteok.com/api"
SOURCE_URL = "https://remoteok.com/faq"
NAME = "Remote OK"
MAX_BYTES = 5_000_000
MAX_ITEMS = 100

REGIONS = {
    "asia": REGION_COUNTRIES["asia only"],
    "europe": REGION_COUNTRIES["europe only"],
    "africa": REGION_COUNTRIES["africa only"],
    "emea": REGION_COUNTRIES["emea only"],
    "latin america": REGION_COUNTRIES["latin america only"],
    "north america": {"United States", "Canada", "Mexico"},
    "oceania": {"Australia", "New Zealand"},
    "middle east": {"Saudi Arabia", "United Arab Emirates", "Qatar", "Oman", "Bahrain", "Kuwait", "Jordan", "Lebanon", "Israel"},
}
SINGLE = {"us only": "United States", "usa only": "United States", "u.s.": "United States",
          "uk only": "United Kingdom", "canada only": "Canada", "united states": "United States",
          "united kingdom": "United Kingdom", "canada": "Canada", "pakistan": "Pakistan",
          "india": "India", "germany": "Germany", "australia": "Australia"}
EMPLOYMENT_TYPES = {"full-time": "full_time", "full time": "full_time", "part-time": "part_time",
                    "part time": "part_time", "contract": "contract", "contractor": "contract",
                    "freelance": "contract", "internship": "internship", "temporary": "temporary",
                    "volunteer": "volunteer"}


# Check whether the job is open to the selected country
def _eligibility(place: str, country: str) -> tuple[bool, list[str], str | None, str]:
    key = normalized(place)
    # Open worldwide
    if key == "worldwide":
        return True, ["Worldwide"], None, "Worldwide (as listed)"
    # Open to a single country
    if key in SINGLE:
        actual = SINGLE[key]
        return not country or normalized(country) == normalized(actual), [actual], actual, actual
    # Open to a region
    if key in REGIONS:
        return not country or normalized(country) in {normalized(c) for c in REGIONS[key]}, [place], None, place
    # Unknown/city-level/"All Locations" is not necessarily worldwide or a country allowlist.
    return not country, [], None, place or "Location eligibility not specified"


# Accept only valid Remote OK job links
def _url(value) -> str | None:
    # Ignore a value that is not text
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        # Check that the link is secure and from Remote OK
        if (parsed.scheme == "https" and parsed.netloc.casefold() in {"remoteok.com", "www.remoteok.com"}
                and not parsed.username and not parsed.password and parsed.path.startswith("/remote-jobs/")):
            return value
    except ValueError:
        pass
    return None


# Convert a date to a standard format
def _date(value) -> str | None:
    try:
        date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return date.astimezone(timezone.utc).isoformat() if date.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


# Find the job type from the tags or title
def _employment_type(title: str, tags: list[str]) -> str | None:
    # Bare "remote", "developer", etc. do not imply a job arrangement.
    tagged = {EMPLOYMENT_TYPES[normalized(tag)] for tag in tags if normalized(tag) in EMPLOYMENT_TYPES}
    # Use the tag if there is exactly one type
    if len(tagged) == 1:
        return tagged.pop()
    role = normalized(title)
    matches = {v for phrase, v in EMPLOYMENT_TYPES.items() if re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", role)}
    # Use the title if it shows exactly one type
    if len(matches) == 1:
        return matches.pop()
    return None


# Return the salary if it is a valid number
def _salary(value) -> int | float | None:
    # Must be a real and sensible number
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 100_000_000:
        return value
    return None


# Download the Remote OK job list
def _download_feed() -> list:
    with httpx.Client(timeout=8, follow_redirects=False, headers={"Accept": "application/json"}) as client:
        with client.stream("GET", FEED_URL) as response:
            response.raise_for_status()
            chunks, length = [], 0
            for chunk in response.iter_bytes():
                length += len(chunk)
                # Stop if the answer is too large
                if length > MAX_BYTES:
                    raise ValueError("Public JSON response exceeded maximum supported size")
                chunks.append(chunk)
    data = json.loads(b"".join(chunks))
    # Stop if the answer has the wrong format
    if not isinstance(data, list) or not data or not isinstance(data[0], dict) or "legal" not in data[0]:
        raise ValueError("Invalid Remote OK public JSON feed")
    return data[1:]


# Get jobs from Remote OK
def fetch_remoteok(title: str, country: str, kind: str, employment_type: str | None,
                   experience_level: str | None) -> tuple[list[dict], dict]:
    now = datetime.now(timezone.utc)
    status = {"name": NAME, "status": "unavailable", "fetched_at": None, "cache_age_seconds": 0,
              "fetched_count": 0, "eligible_count": 0, "truncated": False, "message": "",
              "source_url": SOURCE_URL}
    try:
        items = _download_feed()
    except (httpx.HTTPError, ValueError, UnicodeError):
        status["message"] = "Public JSON feed unavailable; no listings were invented."
        return [], status
    status.update(status="ok", fetched_at=now.isoformat(), fetched_count=min(len(items), MAX_ITEMS),
                  truncated=True, message="Public snapshot of up to 100 listings, not all Remote OK vacancies. Employment type, currency and expiry may be unspecified.")
    wanted = _country(country)
    requested_type = normalized(employment_type).replace("-", "_").replace(" ", "_")
    seen = set()
    jobs = []
    for row in items[:MAX_ITEMS]:
        # Skip an invalid item
        if not isinstance(row, dict):
            continue
        role = row.get("position")
        company = row.get("company")
        source_url = _url(row.get("url")) or _url(row.get("apply_url"))
        identity = str(row.get("id") or "")
        # Skip an incomplete job
        if not isinstance(role, str) or not role.strip() or not source_url or not identity.isdigit():
            continue
        # Skip repeated jobs and titles that do not match
        if identity in seen or (title.strip() and not title_matches(role, title)):
            continue
        tags = row.get("tags")
        tags = [tag for tag in tags if isinstance(tag, str)] if isinstance(tags, list) else []
        job_type = _employment_type(role, tags)
        job_kind = "freelance" if job_type == "contract" else "employment"
        # Skip a job of another type
        if kind != job_kind or (requested_type and job_type != requested_type):
            continue
        level = _level(role)
        # Skip a job of another experience level
        if normalized(experience_level) and level != normalized(experience_level):
            continue
        place = row.get("location")
        eligible, allowed_locations, single, location = _eligibility(place.strip() if isinstance(place, str) else "", wanted)
        # Skip a job not open to the selected country
        if not eligible:
            continue
        description = row.get("description")
        description = _plain(description) if isinstance(description, str) else ""
        seen.add(identity)
        jobs.append({
            "id": "custom-live-" + sha256(("remoteok:" + identity).encode()).hexdigest()[:40],
            "title": role.strip(), "company": company.strip() if isinstance(company, str) else None,
            "location": location, "country": single, "eligible_locations": allowed_locations, "remote": True,
            "employment_type": job_type, "experience_level": level, "description": description,
            "required": [], "source": NAME, "source_url": source_url, "application_url": source_url,
            "published_at": _date(row.get("date")), "expires_at": None,
            "salary_min": _salary(row.get("salary_min")), "salary_max": _salary(row.get("salary_max")),
            "currency": None, "salary_period": None, "kind": job_kind, "status": "listed",
            "fetched_at": now.isoformat(),
        })
    status["eligible_count"] = len(jobs)
    return jobs, status
