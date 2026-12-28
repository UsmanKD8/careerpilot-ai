"""Remotive's permitted public remote-job feed (24-hour publication delay).

Docs and reuse conditions: https://remotive.com/remote-jobs/api
The documented API advises at most four retrievals per day. One anonymous,
bounded snapshot is shared across all local searches for six hours. Candidate
details are never transmitted, and every row retains its own original URL.
"""
from datetime import datetime, timezone
import re
from threading import Lock
import time
from urllib.parse import urlsplit

import httpx

from app.services.job_filters import canonical_country, normalized, posting_country, title_matches
from app.services.live_jobs import (
    FeedError, clean, common_row, https_url, plain, request_json, stamp, status,
)
from app.services.skill_extractor import strip_identifiers

NAME = "Remotive"
DOC = "https://remotive.com/remote-jobs/api"
ENDPOINT = "https://remotive.com/api/remote-jobs"
LIMIT = 300
TTL = 6 * 60 * 60
_lock = Lock()
_snapshot = None
_TYPES = {"full_time": "full_time", "part_time": "part_time", "contract": "contract",
          "freelance": "contract", "internship": "internship"}


# Download the Remotive feed, or reuse the recent copy
def _feed():
    global _snapshot
    with _lock:
        t = time.monotonic()
        # The saved copy is still fresh
        if _snapshot and t - _snapshot[0] < TTL:
            created, raw, fetched, error, truncated = _snapshot
            return raw, fetched, error, truncated, int(t - created)
        try:
            payload = request_json(ENDPOINT, {"limit": LIMIT})
            raw = payload["jobs"]
            truncated = len(raw) >= LIMIT
            fetched = datetime.now(timezone.utc).isoformat()
            error = None
        except (httpx.HTTPError, IOError, FeedError, TypeError, KeyError, ValueError):
            raw, fetched, truncated = [], None, False
            error = "Public feed unavailable. Retrying is deferred to respect the provider's request limits."
        _snapshot = (time.monotonic(), raw[:LIMIT], fetched, error, truncated)
        return _snapshot[1:] + (0,)


def _locations(value):
    """Match explicit candidate countries only; region/specific-timezone labels remain descriptive."""
    label = clean(value, 300)
    # No location was given
    if not label:
        return []
    # Open worldwide
    if normalized(label) in ("worldwide", "anywhere in the world", "work from anywhere"):
        return ["Worldwide"]
    # Do not guess when some places are excluded
    if re.search(r"\b(?:except|excluding|other than|not eligible|not available|outside)\b", label, re.I):
        return []   # do not expand/guess exclusions
    countries = []
    for part in re.split(r"\s*(?:,|;|/|\band\b|\bor\b)\s*", label, flags=re.I):
        # Only bare country/alias. A city or timezone is not a country-wide eligibility statement.
        if "(" in part or re.search(r"time\s*zones?|\btime\b|\bbased\b", part, re.I):
            continue
        country = posting_country(part.strip())
        # Add each country only once
        if country and country not in countries:
            countries.append(country)
    return countries


# Convert the publish date to a standard format
def _published(value):
    aware = stamp(value)
    # The date already has a timezone
    if aware:
        return aware
    # Read a date without a timezone
    if isinstance(value, str):
        try:
            # Remotive commonly returns naive ISO timestamps. Keep the supplied date,
            # but do not label the unspecified clock time as UTC.
            return datetime.fromisoformat(value).date().isoformat()
        except ValueError:
            pass
    return None


# Read the salary range from text
def _salary(value):
    raw = clean(value, 200)
    # Dollar symbol alone is ambiguous (USD/CAD/AUD/etc.). Preserve display text.
    c = re.search(r"\b(USD|EUR|GBP|CAD|AUD|PKR|INR)\b", raw, re.I)
    currency = c.group(1).upper() if c else "EUR" if "€" in raw else "GBP" if "£" in raw else None
    # Skip unclear salaries or a missing currency
    if not currency or re.search(r"\b(?:OTE|up to|from|minimum|maximum)\b", raw, re.I):
        return None, None, None, None, raw
    # Parse only an explicit single value or range with standard decimal/thousand separators.
    stripped = re.sub(r"\b(?:USD|EUR|GBP|CAD|AUD|PKR|INR)\b|[$€£]", "", raw, flags=re.I).strip()
    found = re.match(r"^(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*([kK])?"
                     r"(?:\s*(?:-|–|—|to)\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*([kK])?)?"
                     r"\s*(.*)$", stripped)
    # The salary text could not be read
    if not found:
        return None, None, None, None, raw
    left, left_decimal, left_k, right, right_decimal, right_k, suffix = found.groups()
    suffix = suffix.strip().casefold()
    periods = {"": None, "/hour": "hour", "per hour": "hour", "hourly": "hour",
               "/month": "month", "per month": "month", "monthly": "month",
               "/year": "year", "per year": "year", "yearly": "year", "annually": "year",
               "annual": "year", "per project": "project", "/project": "project"}
    # The pay period is unknown
    if suffix not in periods:
        return None, None, None, None, raw
    amount = lambda n, dec, k: float(n.replace(",", "") + (dec or "")) * (1000 if k else 1)
    minimum = amount(left, left_decimal, left_k)
    maximum = amount(right, right_decimal, right_k) if right else minimum
    # The salary range is not sensible
    if not 0 < minimum <= maximum <= 100_000_000:
        return None, None, None, None, raw
    return minimum, maximum, currency, periods[suffix], raw


# Convert one Remotive job to our format
def _row(raw, title, country, kind, employment_type, experience_level):
    # Skip an invalid item
    if not isinstance(raw, dict):
        return None
    key, source_type = raw.get("id"), raw.get("job_type")
    # Skip a job without a valid id or type
    if not isinstance(key, int) or isinstance(key, bool) or key <= 0 or not isinstance(source_type, str):
        return None
    job_type = _TYPES.get(source_type)
    # Unknown type cannot confidently be placed into the employment/freelance split.
    if not job_type or (kind == "freelance" and job_type != "contract"):
        return None
    # Skip contract jobs in an employment search
    if kind == "employment" and job_type == "contract" and employment_type != "contract":
        return None
    # Skip a job of another type
    if employment_type and employment_type != job_type:
        return None
    # Remotive gives no experience level, so skip
    if experience_level:   # API does not supply seniority
        return None
    name, company = clean(raw.get("title"), 200), clean(raw.get("company_name"), 200)
    url = https_url(raw.get("url"), "remotive.com")
    # Skip an incomplete job
    if not name or not company or not url or not urlsplit(url).path.startswith("/remote-jobs/"):
        return None
    # Skip a title that does not match
    if title and not title_matches(name, title):
        return None
    location = clean(raw.get("candidate_required_location"), 300)
    countries = _locations(location)
    wanted = normalized(canonical_country(country))
    # Skip a job not open to the selected country
    if wanted and "Worldwide" not in countries and not any(normalized(c) == wanted for c in countries):
        return None
    description = strip_identifiers(plain(raw.get("description"))).strip()
    # Skip a job without a description
    if not description:
        return None
    minimum, maximum, currency, period, salary_text = _salary(raw.get("salary"))
    row = common_row(NAME, str(key), name, company, location or "Location not specified", countries,
                     [job_type], [], description, url, url, _published(raw.get("publication_date")),
                     None, minimum, maximum, currency, period)
    row.update(source_job_type=source_type, salary_text=salary_text or None, publication_delay_hours=24)
    return row


# Get jobs from Remotive
def fetch_remotive(title, country, kind, employment_type=None, experience_level=None):
    # Skip Remotive for filters it does not support
    if experience_level or (employment_type and employment_type not in set(_TYPES.values())):
        return [], status(NAME, DOC, "not_applicable",
                          message="The public Remotive feed has no explicit seniority field or requested type.")
    # Freelance search works only with contract jobs
    if kind == "freelance" and employment_type and employment_type != "contract":
        return [], status(NAME, DOC, "not_applicable", message="Freelance results require explicit contract/freelance type.")
    raw, fetched, error, truncated, age = _feed()
    rows = [row for value in raw if (row := _row(value, title, country, kind, employment_type, experience_level))]
    message = error or (
        "Official Remotive public API, delayed by 24 hours. A bounded recent feed snapshot is shared for six hours. "
        "Country matches require explicit country/worldwide metadata; verify exact eligibility, salary and availability at Remotive."
    )
    return rows, status(NAME, DOC, "unavailable" if error else "cached" if age > 0 else "ok",
                        fetched_at=fetched, cache_age_seconds=age, fetched_count=len(raw),
                        eligible_count=len(rows), truncated=truncated, message=message)
