"""Read-only, opt-in employer public ATS feeds (never a global job index).

Official docs:
https://developers.greenhouse.io/job-board.html
https://github.com/lever/postings-api

Set CAREERPILOT_GREENHOUSE_BOARDS to comma-separated Greenhouse board URL
tokens, and/or CAREERPILOT_LEVER_SITES to comma-separated Lever site names.
Lever EU instance: prefix the site name with eu:. No default employers,
credentials, candidate information, scraping, or application API calls.

Fresh responses are bounded, by default, to three boards and 100 postings per
board (CAREERPILOT_ATS_MAX_BOARDS, CAREERPILOT_ATS_MAX_PER_BOARD), at most 15 seconds of provider request time. The
registry owns cache/TTL. Unknown location/type restrictions stay unknown.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import json
import math
import os
import re
import time
from urllib.parse import urlsplit

import httpx

from app.services.job_filters import canonical_country, normalized, posting_country, title_matches


GREENHOUSE_DOCS = "https://developers.greenhouse.io/job-board.html"
LEVER_DOCS = "https://github.com/lever/postings-api"
MAX_BOARDS = int(os.getenv("CAREERPILOT_ATS_MAX_BOARDS", 3))
MAX_PER_BOARD = int(os.getenv("CAREERPILOT_ATS_MAX_PER_BOARD", 100))
LEVER_PAGE_SIZE = 50
MAX_BYTES = 8_000_000
TIME_LIMIT = 15
TOKEN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")

# ISO codes are supplied directly by Lever; unmapped values stay explicit codes.
COUNTRIES = dict(zip(
    "US GB UK CA DE FR ES IT PT NL BE CH AT SE NO DK FI IS IE PL CZ GR RO HU BG SK HR SI EE LV LT UA TR IL AE SA QA OM BH KW JO LB EG MA TN DZ ZA NG KE GH TZ UG ET IN PK BD LK NP AF CN JP KR TW SG MY ID PH TH VN AU NZ MX BR AR CL CO PE EC UY CR PA".split(),
    ("United States|United Kingdom|United Kingdom|Canada|Germany|France|Spain|Italy|Portugal|Netherlands|Belgium|Switzerland|Austria|Sweden|Norway|Denmark|Finland|Iceland|Ireland|Poland|Czechia|Greece|Romania|Hungary|Bulgaria|Slovakia|Croatia|Slovenia|Estonia|Latvia|Lithuania|Ukraine|Turkey|Israel|United Arab Emirates|Saudi Arabia|Qatar|Oman|Bahrain|Kuwait|Jordan|Lebanon|Egypt|Morocco|Tunisia|Algeria|South Africa|Nigeria|Kenya|Ghana|Tanzania|Uganda|Ethiopia|India|Pakistan|Bangladesh|Sri Lanka|Nepal|Afghanistan|China|Japan|South Korea|Taiwan|Singapore|Malaysia|Indonesia|Philippines|Thailand|Vietnam|Australia|New Zealand|Mexico|Brazil|Argentina|Chile|Colombia|Peru|Ecuador|Uruguay|Costa Rica|Panama").split("|"),
))


# Converts HTML to plain text
class _Text(HTMLParser):
    # Start with empty text
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    # Handle an opening HTML tag
    def handle_starttag(self, tag, attrs):
        # Ignore script and style content
        if tag in {"script", "style"}:
            self.hidden += 1
        # Start a new line for block tags
        elif tag in {"br", "li", "p", "div", "h1", "h2", "h3", "tr"} and not self.hidden:
            self.parts.append("\n")

    # Handle a closing HTML tag
    def handle_endtag(self, tag):
        # Script or style content has ended
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1
        # End the line after block tags
        elif tag in {"li", "p", "div", "h1", "h2", "h3", "tr"} and not self.hidden:
            self.parts.append("\n")

    # Collect the visible text
    def handle_data(self, data):
        # Keep the text only if it is not hidden
        if not self.hidden:
            self.parts.append(data)


# Convert HTML to clean plain text
def _plain(value):
    parser = _Text()
    parser.feed(unescape(str(value or "")))
    return re.sub(r"\s+", " ", "".join(parser.parts)).strip()[:16000]


# Clean the text and limit its length
def _clean(value, limit=300):
    return str(value or "").strip()[:limit]


# Accept only secure web links
def _https(value):
    try:
        exact = _clean(value, 4000)
        parsed = urlsplit(exact)
        # Check that the link is secure and has no login data
        if (parsed.scheme == "https" and parsed.hostname
                and not parsed.username and not parsed.password and parsed.port in (None, 443)):
            return exact
    except ValueError:
        pass
    return None


# Read a date from text
def _date(value):
    # No valid date was given
    if not isinstance(value, str) or not value:
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except ValueError:
        return None


# Convert a date to a standard format
def _iso(value):
    date = _date(value)
    return date.isoformat() if date else None


# Find the country in a location text
def _country(value):
    text = _clean(value)
    return COUNTRIES.get(text.upper(), canonical_country(text)) if text else None


# Get the list of countries from the locations
def _locations(values):
    result = []
    for location in values:
        text = _clean(location)
        # Skip an empty location
        if not text:
            continue
        # Only known explicit countries or documented source location strings.
        country = posting_country(text) or COUNTRIES.get(text.upper())
        # Add each country only once
        if country and country not in result:
            result.append(country)
    return result


_TYPES = {
    "full time": "full_time", "fulltime": "full_time", "regular full time (salary)": "full_time",
    "regular full time (hourly)": "full_time", "part time": "part_time",
    "regular part time (hourly)": "part_time", "regular part time (salary)": "part_time",
    "parttime": "part_time", "contract": "contract", "contractor": "contract",
    "freelance": "contract", "intern": "internship", "internship": "internship",
    "temporary": "temporary", "volunteer": "volunteer",
}


# Convert the job type to a standard value
def _type(value):
    key = normalized(value).replace("-", " ").replace("_", " ")
    return _TYPES.get(key)


# Find the experience level from the level or title
def _level(value, title):
    key = normalized(value or title)
    # Internship
    if re.search(r"\b(?:intern|internship)\b", key): return "internship"
    # Entry level
    if re.search(r"\b(?:entry[- ]level|junior)\b", key): return "entry"
    # Associate level
    if re.search(r"\bassociate\b", key): return "associate"
    # Mid or senior level
    if re.search(r"\b(?:senior|mid[- ]level|mid[- ]senior)\b", key): return "mid-senior"
    # Director level
    if re.search(r"\bdirector\b", key): return "director"
    # Executive level
    if re.search(r"\bexecutive\b", key): return "executive"
    return None


# Find out whether the job is remote
def _remote(value, location):
    key = normalized(value).replace("-", "").replace("_", "").replace(" ", "")
    # The job is remote
    if key == "remote":
        return True
    # The job is hybrid or on-site
    if key in {"hybrid", "onsite", "inperson"}:
        return False
    # A source explicitly labeling an unspecified or worldwide remote location.
    return True if re.match(r"^remote(?:$|\b|\()", normalized(location)) else None


# Read the salary range, currency and period
def _salary(raw):
    # No salary data was given
    if not isinstance(raw, dict):
        return None, None, None, None
    lo, hi = raw.get("min"), raw.get("max")
    # Return the value only if it is a valid number
    def number(v):
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0 else None
    lo, hi = number(lo), number(hi)
    currency = _clean(raw.get("currency"), 10) or None
    period = _clean(raw.get("interval"), 40) or None
    return lo, hi, currency, period


# Build one job record in our standard format
def _base(source, token, key, title, company, location, countries, remote, employment, level,
          description, source_url, application_url, published_at, expires_at, now,
          salary=None, category=None):
    # Skip a job without id, title or link
    if not key or not title or not source_url:
        return None
    # Skip an expired job
    if expires_at and _date(expires_at) and _date(expires_at) <= now:
        return None
    lo, hi, currency, period = _salary(salary)
    return {
        "id": "custom-live-" + sha256(f"{source}:{token}:{key}".encode()).hexdigest()[:40],
        "title": _clean(title, 200), "company": _clean(company, 200) or None,
        "location": _clean(location) or "Not specified", "country": countries[0] if len(countries) == 1 else None,
        "eligible_locations": countries, "remote": remote, "employment_type": employment,
        "experience_level": level, "description": description, "category": _clean(category, 100) or None,
        "required": [], "source": source, "source_url": source_url, "application_url": application_url or source_url,
        "published_at": published_at, "expires_at": expires_at, "salary_min": lo, "salary_max": hi,
        "currency": currency, "salary_period": period, "kind": "freelance" if employment == "contract" else "employment",
        "status": "listed", "fetched_at": now.isoformat(),
    }


# Convert one Greenhouse job to our format
def _greenhouse(row, token, now):
    # Skip invalid items and posts that are not real jobs
    if not isinstance(row, dict) or ("internal_job_id" in row and row["internal_job_id"] is None):
        return None
    location = row.get("location") or {}
    location = location.get("name") if isinstance(location, dict) else location
    offices = row.get("offices")
    office_locations = [o.get("location") for o in offices if isinstance(o, dict)] if isinstance(offices, list) else []
    # Some boards name the office after its country and leave the office location empty.
    office_names = [_clean(o.get("name")) for o in offices if isinstance(o, dict)] if isinstance(offices, list) else []
    countries = _locations([location, *office_locations, *(n for n in office_names if n in COUNTRIES.values())])
    metadata = row.get("metadata")
    fields = {normalized(m.get("name")): m.get("value") for m in metadata if isinstance(m, dict)} if isinstance(metadata, list) else {}
    departments = row.get("departments")
    category = ", ".join(_clean(d.get("name")) for d in departments if isinstance(d, dict) and d.get("name")) if isinstance(departments, list) else None
    employment = _type(fields.get("employment type") or fields.get("commitment"))
    remote = _remote(fields.get("workplace type") or fields.get("work arrangement"), location)
    return _base("Greenhouse", token, row.get("id"), row.get("title"), row.get("company_name") or f"Board: {token}",
                 location, countries, remote, employment, _level(fields.get("seniority"), row.get("title")),
                 _plain(row.get("content")), _https(row.get("absolute_url")), None,
                 _iso(row.get("first_published")), _iso(row.get("application_deadline")), now, category=category)


# Convert one Lever job to our format
def _lever(row, token, now):
    # Skip an invalid item
    if not isinstance(row, dict):
        return None
    categories = row.get("categories")
    categories = categories if isinstance(categories, dict) else {}
    location = categories.get("location")
    all_locations = categories.get("allLocations")
    countries = _locations([location, *(all_locations if isinstance(all_locations, list) else [])])
    source_country = _country(row.get("country"))
    # Add the job's own country if it is missing
    if source_country and source_country not in countries:
        countries.append(source_country)
    parts = [row.get("descriptionPlain") or row.get("description")]
    for lst in row.get("lists") or []:
        # Add the extra description lists
        if isinstance(lst, dict):
            parts.extend([lst.get("text"), lst.get("content")])
    parts.append(row.get("additionalPlain") or row.get("additional"))
    employment = _type(categories.get("commitment"))
    return _base("Lever", token, row.get("id"), row.get("text"), row.get("company_name") or f"Site: {token}",
                 location, countries, _remote(row.get("workplaceType"), location), employment,
                 _level(categories.get("level"), row.get("text")),
                 _plain(" ".join(str(p) for p in parts if p)), _https(row.get("hostedUrl")),
                 _https(row.get("applyUrl")), None, None, now, salary=row.get("salaryRange"),
                 category=categories.get("department") or categories.get("team"))


# Check that a job matches the search filters
def _matches(job, title, country, kind, employment_type, experience_level, remote):
    wanted = _country(country)
    locations = job["eligible_locations"]
    # The job is not listed for the selected country
    if wanted and wanted not in locations:
        # Do not interpret a generic 'Remote' posting as open to every country.
        if not (job["remote"] is True and normalized(job["location"]) in
                {"remote - worldwide", "remote (worldwide)", "remote, worldwide", "remote anywhere", "worldwide remote", "anywhere in the world"}):
            return False
    target_type = normalized(employment_type).replace("-", "_").replace(" ", "_")
    return (
        (not title.strip() or title_matches(job["title"], title))
        and job["kind"] == kind
        and (not target_type or job["employment_type"] == target_type)
        and (not normalized(experience_level) or job["experience_level"] == normalized(experience_level))
        and (remote is None or job["remote"] is remote)
    )


# Download JSON safely with time and size limits
def _read_json(url, params, timeout):
    deadline = time.monotonic() + timeout
    with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False,
                      headers={"Accept": "application/json", "User-Agent": "CareerPilot/1.0 (public job discovery)"}) as client:
        with client.stream("GET", url, params=params) as response:
            response.raise_for_status()
            chunks, count = [], 0
            for data in response.iter_bytes():
                # Stop if the download takes too long
                if time.monotonic() > deadline:
                    raise ValueError("Public board response exceeded time limit")
                count += len(data)
                # Stop if the answer is too large
                if count > MAX_BYTES:
                    raise ValueError("Public board response too large")
                chunks.append(data)
    return json.loads(b"".join(chunks))


# Read the company names from the settings
def _configured(env_name, lever=False):
    raw = [s.strip() for s in os.getenv(env_name, "").split(",") if s.strip()]
    tokens = []
    invalid = False
    for item in raw:
        eu = lever and item.startswith("eu:")
        token = item[3:] if eu else item
        # Note an invalid company name
        if not TOKEN.fullmatch(token):
            invalid = True
            continue
        pair = (token, eu)
        # Add each company only once
        if pair not in tokens:
            tokens.append(pair)
    return tokens[:MAX_BOARDS], invalid or len(tokens) > MAX_BOARDS


# Get jobs from Greenhouse or Lever company boards
def _fetch(source, title, country, kind, employment_type, experience_level, remote):
    lever = source == "Lever"
    env_name = "CAREERPILOT_LEVER_SITES" if lever else "CAREERPILOT_GREENHOUSE_BOARDS"
    docs = LEVER_DOCS if lever else GREENHOUSE_DOCS
    boards, capped = _configured(env_name, lever)
    status = {"name": source, "status": "not_applicable", "fetched_at": None, "cache_age_seconds": 0,
              "fetched_count": 0, "eligible_count": 0, "truncated": capped,
              "message": "", "source_url": docs}
    # No companies are set up
    if not boards:
        status["message"] = f"Optional public employer boards; configure valid board tokens in {env_name}. No global search or default employer is queried."
        # Companies were given, but none is valid
        if capped:
            status.update(status="unavailable", message="No valid employer board token; no network request performed.")
        return [], status
    now = datetime.now(timezone.utc)
    deadline = time.monotonic() + TIME_LIMIT
    jobs, seen = [], set()
    successful, failed = 0, 0
    for token, eu in boards:
        fetched = 0
        try:
            # Lever returns jobs page by page
            if lever:
                host = "api.eu.lever.co" if eu else "api.lever.co"
                url = f"https://{host}/v0/postings/{token}"
                for skip in range(0, MAX_PER_BOARD, LEVER_PAGE_SIZE):
                    remaining = deadline - time.monotonic()
                    # The time limit was reached
                    if remaining <= 0:
                        raise ValueError("Provider deadline reached")
                    batch = _read_json(url, {"mode": "json", "skip": skip, "limit": LEVER_PAGE_SIZE}, min(6, remaining))
                    # Lever must return a list of jobs
                    if not isinstance(batch, list):
                        raise ValueError("Unexpected board format")
                    rows = batch[:LEVER_PAGE_SIZE]
                    fetched += len(rows)
                    for row in rows:
                        job = _lever(row, token, now)
                        # Add the job if it is new and matches the search
                        if job and job["id"] not in seen and _matches(job, title, country, kind, employment_type, experience_level, remote):
                            seen.add(job["id"])
                            jobs.append(job)
                    # More jobs exist than we read
                    if len(batch) > LEVER_PAGE_SIZE:
                        status["truncated"] = True
                    # This was the last page
                    if len(batch) < LEVER_PAGE_SIZE:
                        break
                    # The limit per company was reached
                    if skip + LEVER_PAGE_SIZE == MAX_PER_BOARD:
                        status["truncated"] = True
            else:
                remaining = deadline - time.monotonic()
                # The time limit was reached
                if remaining <= 0:
                    raise ValueError("Provider deadline reached")
                payload = _read_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs",
                                     {"content": "true"}, min(6, remaining))
                # The answer must contain a list of jobs
                if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
                    raise ValueError("Unexpected board format")
                rows = payload["jobs"]
                total = (payload.get("meta") or {}).get("total")
                fetched = min(len(rows), MAX_PER_BOARD)
                status["truncated"] = status["truncated"] or len(rows) > MAX_PER_BOARD or (isinstance(total, int) and total > fetched)
                for row in rows[:MAX_PER_BOARD]:
                    job = _greenhouse(row, token, now)
                    # Add the job if it is new and matches the search
                    if job and job["id"] not in seen and _matches(job, title, country, kind, employment_type, experience_level, remote):
                        seen.add(job["id"])
                        jobs.append(job)
            successful += 1
        except (httpx.HTTPError, ValueError, TypeError):
            failed += 1
        status["fetched_count"] += fetched
    status.update(status="ok" if successful and not failed else "partial" if successful or jobs else "unavailable",
                  fetched_at=now.isoformat() if successful or jobs else None, eligible_count=len(jobs),
                  truncated=status["truncated"] or bool(failed),
                  message=(f"{successful}/{len(boards)} configured employer boards fetched; {failed} failed. "
                           f"Counts are only these employer boards (up to {MAX_PER_BOARD} postings per board), not global vacancies. "
                           "Country and remote restrictions use explicit available metadata; unknown values are not assumed eligible. Contract listings are employer engagements, not marketplace projects."))
    return jobs, status


# Get jobs from Greenhouse
def fetch_greenhouse(title="", country="", kind="employment", employment_type=None, experience_level=None, remote=None):
    return _fetch("Greenhouse", title, country, kind, employment_type, experience_level, remote)


# Get jobs from Lever
def fetch_lever(title="", country="", kind="employment", employment_type=None, experience_level=None, remote=None):
    return _fetch("Lever", title, country, kind, employment_type, experience_level, remote)

# SmartRecruiters explicitly documents the anonymous PUBLIC Posting API.
# https://developers.smartrecruiters.com/docs/authentication
# https://developers.smartrecruiters.com/reference/v1listpostings
# List payloads omit descriptions/links. Read selected public posting details
# via fixed host + validated IDs, never follow arbitrary "ref" URLs. Do not
# send authorization headers, internal filters, profile/CV or application data.
SMART_DOCS = "https://developers.smartrecruiters.com/docs/posting-api"
SMART_LIST_LIMIT = 50
SMART_DETAIL_LIMIT = int(os.getenv("CAREERPILOT_ATS_MAX_DETAILS", 12))
SMART_LINK_HOSTS = {"jobs.smartrecruiters.com", "careers.smartrecruiters.com", "www.smartrecruiters.com", "smartrecruiters.com"}


# Return the value if it is a dictionary, else an empty one
def _object(value):
    return value if isinstance(value, dict) else {}


# Get the basic fields of a SmartRecruiters job
def _smart_shape(row):
    loc = _object(row.get("location"))
    country = _country(loc.get("country"))
    location = ", ".join(str(v) for v in (loc.get("city"), loc.get("region"), country) if v)
    remote = loc.get("remote") if isinstance(loc.get("remote"), bool) else None
    employment = _type(_object(row.get("typeOfEmployment")).get("label"))
    level = _level(_object(row.get("experienceLevel")).get("label") or _object(row.get("experienceLevel")).get("id"), row.get("name"))
    return {
        "title": _clean(row.get("name"), 200),
        "location": location,
        "eligible_locations": [country] if country else [],
        "remote": remote,
        "employment_type": employment,
        "experience_level": level,
        "kind": "freelance" if employment == "contract" else "employment",
    }


# Accept only valid SmartRecruiters links
def _smart_link(value):
    value = _https(value)
    return value if value and urlsplit(value).hostname in SMART_LINK_HOSTS else None


# Convert one SmartRecruiters job to our format
def _smart_job(summary, detail, token, now):
    # Skip closed or invalid jobs
    if not isinstance(detail, dict) or detail.get("active") is False:
        return None
    # New detail values override list metadata, but missing detail fields do not
    # erase the confirmed summary fields. Avoid unrelated employee/creator data.
    row = dict(summary)
    row.update({k: v for k, v in detail.items() if v is not None})
    shape = _smart_shape(row)
    # Skip if the details belong to another job
    if detail.get("id") and str(detail["id"]) != str(summary["id"]):
        return None
    key = summary["id"]
    sections = _object(_object(row.get("jobAd")).get("sections"))
    description = _plain(" ".join(
        str(v.get("text") or "") for k, v in sections.items()
        if k in {"companyDescription", "jobDescription", "qualifications", "additionalInformation"} and isinstance(v, dict)
    ))
    posting = _smart_link(row.get("postingUrl"))
    application = _smart_link(row.get("applyUrl"))
    # Some public detail payloads expose only the provider's direct apply URL.
    return _base("SmartRecruiters", token, key, shape["title"],
                 _object(row.get("company")).get("name") or f"Company board: {token}",
                 shape["location"], shape["eligible_locations"], shape["remote"],
                 shape["employment_type"], shape["experience_level"], description,
                 posting or application, application, _iso(row.get("releasedDate")), None, now,
                 category=_object(row.get("department")).get("label"))


def fetch_smartrecruiters(title="", country="", kind="employment", employment_type=None,
                          experience_level=None, remote=None):
    """Optional bounded recent employer listings, public destination only."""
    env_name = "CAREERPILOT_SMARTRECRUITERS_COMPANIES"
    boards, capped = _configured(env_name)
    status = {"name": "SmartRecruiters", "status": "not_applicable", "fetched_at": None, "cache_age_seconds": 0,
              "fetched_count": 0, "eligible_count": 0, "truncated": capped,
              "message": "", "source_url": SMART_DOCS}
    # No companies are set up
    if not boards:
        status["message"] = f"Optional public employer boards; configure valid company identifiers in {env_name}. No global search or default employer is queried."
        # Companies were given, but none is valid
        if capped:
            status.update(status="unavailable", message="No valid company identifier; no network request performed.")
        return [], status

    now = datetime.now(timezone.utc)
    deadline = time.monotonic() + TIME_LIMIT
    jobs, seen = [], set()
    successful, failed, detail_failed, details = 0, 0, 0, 0
    # Let the provider filter by country, so a large employer's matching jobs are not beyond the list limit.
    code = next((c.lower() for c, name in COUNTRIES.items() if country and name == canonical_country(country)), None)
    listing = {"destination": "PUBLIC", "limit": SMART_LIST_LIMIT, "offset": 0, **({"country": code} if code else {})}
    for token, _ in boards:
        endpoint = f"https://api.smartrecruiters.com/v1/companies/{token}/postings"
        try:
            remain = deadline - time.monotonic()
            # The time limit was reached
            if remain <= 0:
                raise ValueError("Provider deadline reached")
            listed = _read_json(endpoint, listing, min(remain, 5))
            # Stop if the answer has the wrong format
            if not isinstance(listed, dict) or not isinstance(listed.get("content"), list):
                raise ValueError("Unexpected provider format")
            rows = listed["content"]
            total = listed.get("totalFound")
            status["fetched_count"] += min(len(rows), SMART_LIST_LIMIT)
            status["truncated"] |= len(rows) > SMART_LIST_LIMIT or (isinstance(total, int) and total > SMART_LIST_LIMIT)
            successful += 1
        except (httpx.HTTPError, ValueError, TypeError):
            failed += 1
            continue

        for summary in rows[:SMART_LIST_LIMIT]:
            # Skip an invalid item
            if not isinstance(summary, dict):
                continue
            posting_id = str(summary.get("id") or "")
            # Skip a job with an invalid id
            if not TOKEN.fullmatch(posting_id):
                continue
            shape = _smart_shape(summary)
            # Skip jobs that do not match before loading details
            if not shape["title"] or not _matches(shape, title, country, kind, employment_type, experience_level, remote):
                continue
            # The limit for details or time was reached
            if details >= SMART_DETAIL_LIMIT or deadline <= time.monotonic():
                status["truncated"] = True
                continue
            # ID is validated, path is constructed using the fixed public API.
            # Ignore "ref" because untrusted response URLs cannot direct requests.
            details += 1
            try:
                detail = _read_json(f"{endpoint}/{posting_id}", {}, min(5, deadline - time.monotonic()))
                job = _smart_job(summary, detail, token, now)
                # Add the job if it is new and matches the search
                if job and job["id"] not in seen and _matches(job, title, country, kind, employment_type, experience_level, remote):
                    seen.add(job["id"])
                    jobs.append(job)
            except (httpx.HTTPError, ValueError, TypeError):
                detail_failed += 1

    status.update(status="ok" if successful and not failed and not detail_failed else "partial" if successful else "unavailable",
                  fetched_at=now.isoformat() if successful else None, eligible_count=len(jobs),
                  truncated=status["truncated"] or bool(failed or detail_failed),
                  message=(f"{successful}/{len(boards)} configured public company boards fetched; "
                           f"{details} eligible posting details requested, {failed} board failures, {detail_failed} detail failures. "
                           f"At most {SMART_LIST_LIMIT} recent summaries per company and {SMART_DETAIL_LIMIT} eligible detail requests per search; "
                           "these are bounded employer-specific results, not global vacancies. "
                           "Country and remote restrictions rely on source metadata. No internal postings or applications accessed."))
    return jobs, status
