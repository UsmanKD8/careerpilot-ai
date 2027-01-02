"""Small, bounded, keyless remote-job discovery adapters.

Official docs: https://himalayas.app/docs/remote-jobs-api and
https://jobicy.com/jobs-rss-feed. No profile/CV text goes to providers.
Public feed results are not guarantees that a vacancy remains open.
"""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
from inspect import signature
from threading import Lock
from urllib.parse import parse_qsl, urlsplit
import logging
import math
import re
import time

import httpx
import numpy as np

from app.config import settings
from app.ml.scoring import hybrid_score
from app.ml.vectorizer import job_text
from app.services.job_filters import canonical_country, title_matches
from app.services.job_matcher import get_index
from app.services.skill_extractor import get_extractor
from app.utils.dataset import categorize

# Do not log job-search query URLs or any optional provider credential paths.
logging.getLogger("httpx").setLevel(logging.WARNING)

HIMALAYAS = "https://himalayas.app/jobs/api/search"
JOBICY = "https://jobicy.com/api/jobs"
HIMALAYAS_DOC = "https://himalayas.app/docs/remote-jobs-api"
JOBICY_DOC = "https://jobicy.com/jobs-rss-feed"
CACHE_TTL = 3600  # identical anonymous feed searches reused for an hour
CACHE_LIMIT = 36
MAX_PAGES = 2
MAX_BYTES = 12 * 1024 * 1024
_cache = OrderedDict()
_cache_lock = Lock()

TYPE_NAMES = {
    "full time": "full_time", "part time": "part_time", "contract": "contract",
    "contractor": "contract", "freelance": "contract", "intern": "internship",
    "internship": "internship", "temporary": "temporary", "volunteer": "volunteer", "other": "other",
}
LEVEL_NAMES = {
    "entry level": "entry", "entry": "entry", "junior": "entry", "associate": "associate",
    "mid level": "mid-senior", "midweight": "mid-senior", "mid": "mid-senior",
    "mid senior": "mid-senior", "senior": "mid-senior", "manager": "mid-senior",
    "director": "director", "executive": "executive", "internship": "internship", "intern": "internship",
}
H_TYPES = {"full_time": "Full Time", "part_time": "Part Time", "contract": "Contractor",
           "internship": "Intern", "temporary": "Temporary", "volunteer": "Volunteer", "other": "Other"}
J_TYPES = {"full_time": "full-time", "part_time": "part-time", "contract": "contract", "internship": "internship"}
H_LEVELS = {"entry": "Entry-level", "mid-senior": "Mid-level,Senior,Manager", "director": "Director", "executive": "Executive"}
J_LEVELS = {"entry": "entry-level,junior", "mid-senior": "midweight,senior", "director": "director"}
ISO = dict(pair.split(":") for pair in (
    "United States:US|United Kingdom:GB|Pakistan:PK|India:IN|Canada:CA|Germany:DE|Kenya:KE|"
    "United Arab Emirates:AE|Saudi Arabia:SA|Qatar:QA|Oman:OM|Bahrain:BH|Kuwait:KW|Australia:AU|"
    "New Zealand:NZ|Ireland:IE|France:FR|Netherlands:NL|Spain:ES|Italy:IT|Portugal:PT|Belgium:BE|"
    "Switzerland:CH|Austria:AT|Sweden:SE|Norway:NO|Denmark:DK|Finland:FI|Iceland:IS|Poland:PL|"
    "Czechia:CZ|Greece:GR|Turkey:TR|Ukraine:UA|Romania:RO|Bulgaria:BG|Hungary:HU|Slovakia:SK|"
    "Croatia:HR|Slovenia:SI|Serbia:RS|Estonia:EE|Latvia:LV|Lithuania:LT|Russia:RU|Georgia:GE|"
    "Armenia:AM|Azerbaijan:AZ|Israel:IL|Jordan:JO|Lebanon:LB|Egypt:EG|Morocco:MA|Tunisia:TN|"
    "Algeria:DZ|South Africa:ZA|Nigeria:NG|Ghana:GH|Ethiopia:ET|Tanzania:TZ|Uganda:UG|China:CN|"
    "Japan:JP|South Korea:KR|Taiwan:TW|Singapore:SG|Malaysia:MY|Indonesia:ID|Philippines:PH|"
    "Thailand:TH|Vietnam:VN|Bangladesh:BD|Sri Lanka:LK|Nepal:NP|Afghanistan:AF|Mexico:MX|"
    "Brazil:BR|Argentina:AR|Chile:CL|Colombia:CO|Peru:PE|Costa Rica:CR|Panama:PA|Ecuador:EC|"
    "Uruguay:UY|Paraguay:PY|Bolivia:BO"
).split("|"))
ISO_NAMES = {code: country for country, code in ISO.items()}

INTEGRATIONS = [
    {"name": "Himalayas", "status": "public_api", "url": HIMALAYAS_DOC,
     "reason": "Keyless remote jobs search; attribution and unchanged applicationLink required."},
    {"name": "Jobicy", "status": "public_api", "url": JOBICY_DOC,
     "reason": "Free public remote feed; original Jobicy listing links, seven-day listing window and publication delay."},
    {"name": "We Work Remotely", "status": "public_api", "url": "https://weworkremotely.com/remote-job-rss-feed",
     "reason": "Public RSS snapshot; original listing link and source credit."},
    {"name": "WordPress Jobs", "status": "public_api", "url": "https://jobs.wordpress.net/",
     "reason": "Official RSS; only explicitly freelance/contract project listings shown."},
    {"name": "Remote OK", "status": "public_api", "url": "https://remoteok.com/faq",
     "reason": "Free public JSON snapshot; attributed source links and bounded latest listings."},
    {"name": "Arbeitnow", "status": "public_api", "url": "https://www.arbeitnow.com/blog/job-board-api",
     "reason": "Keyless public EU/UK listings API for personal/non-commercial use."},
    {"name": "Greenhouse", "status": "configuration_required", "url": "https://developers.greenhouse.io/job-board.html",
     "reason": "Public employer-specific job board; configure an authorized employer board token."},
    {"name": "Lever", "status": "configuration_required", "url": "https://github.com/lever/postings-api",
     "reason": "Public employer-specific postings; configure an authorized employer site token."},
    {"name": "SmartRecruiters", "status": "configuration_required", "url": "https://developers.smartrecruiters.com/",
     "reason": "Anonymous employer-specific Posting API; requires explicitly configured company IDs."},
    {"name": "Ashby", "status": "not_connected", "url": "https://developers.ashbyhq.com/",
     "reason": "Public job-posting API is not authorized for aggregator tools; partner job-feed permission needed."},
    {"name": "Remotive", "status": "public_api", "url": "https://remotive.com/remote-jobs/api",
     "reason": "Public API listings delayed 24 hours; mandatory original listing link and credit."},
    {"name": "Jooble", "status": "api_key_required", "url": "https://jooble.org/api/about",
     "reason": "Optional country-specific authorized API key; not enabled by default."},
    {"name": "USAJOBS", "status": "api_key_required", "url": "https://developer.usajobs.gov/",
     "reason": "Optional official US government job search API requires a registered key and email."},
    {"name": "Adzuna", "status": "not_connected", "url": "https://developer.adzuna.com/",
     "reason": "Key and licensing/branding conditions for the intended derived-listing experience; not integrated."},
    {"name": "The Muse", "status": "not_connected", "url": "https://www.themuse.com/terms",
     "reason": "Published automated aggregation/AI usage restrictions; not integrated."},
    {"name": "LinkedIn", "status": "not_connected", "url": "https://learn.microsoft.com/en-us/linkedin/talent/job-postings/api/overview",
     "reason": "Partner-approved job-posting API is not a keyless general job-search feed."},
    {"name": "Meta / Facebook", "status": "not_connected", "url": "https://developers.facebook.com/",
     "reason": "No official general public employment-discovery feed verified for this use."},
    {"name": "Upwork", "status": "authorization_required", "url": "https://www.upwork.com/developer/",
     "reason": "Developer credentials, OAuth and authorization/terms required for marketplace access."},
    {"name": "Fiverr", "status": "authorization_required", "url": "https://www.fiverr.com/docs",
     "reason": "Approved app/OAuth required; public talent discovery is not a freelance project vacancy feed."},
    {"name": "Freelancer", "status": "authorization_required", "url": "https://developer.freelancer.com/",
     "reason": "Authorized API access and marketplace data-use restrictions; not a keyless feed."},
]


# Current time in UTC
def now():
    return datetime.now(timezone.utc)


# Convert a date to a standard format
def stamp(value):
    # No date was given
    if value is None or value == "":
        return None
    try:
        # The date is a number (Unix time)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            dt = datetime.fromtimestamp(value, timezone.utc)
        # The date is text
        elif isinstance(value, str):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            # Reject a date without a timezone
            if dt.tzinfo is None:
                return None  # no invented timezone
        else:
            return None
        return dt.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError, OSError):
        return None


# Check whether a job has expired
def expired(value):
    parsed = stamp(value)
    return bool(parsed and datetime.fromisoformat(parsed) <= now())


# Clean spaces and limit the text length
def clean(value, limit=500):
    return re.sub(r"\s+", " ", value).strip()[:limit] if isinstance(value, str) else ""


# Converts HTML to plain text
class PlainText(HTMLParser):
    # Start with empty text
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    # Handle an opening HTML tag
    def handle_starttag(self, tag, attrs):
        # Ignore script and style content
        if tag in ("script", "style"):
            self.hidden += 1
        # Start a new line for block tags
        if tag in ("p", "br", "li", "div", "h1", "h2", "h3", "h4", "ul", "ol"):
            self.parts.append("\n")

    # Handle a closing HTML tag
    def handle_endtag(self, tag):
        # Script or style content has ended
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        # End the line after block tags
        if tag in ("p", "li", "div", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    # Collect the visible text
    def handle_data(self, data):
        # Keep the text only if it is not hidden
        if not self.hidden:
            self.parts.append(data)


# Convert HTML to clean plain text
def plain(value):
    # Return empty text if the value is not text
    if not isinstance(value, str):
        return ""
    parser = PlainText()
    try:
        parser.feed(value[:120000])
        return "\n".join(line for line in (clean(x, 16000) for x in "".join(parser.parts).splitlines()) if line)[:16000]
    except ValueError:
        return clean(value, 16000)


# Accept only secure links from the given site
def https_url(value, domain):
    # Reject invalid or very long links
    if not isinstance(value, str) or len(value) > 2000 or re.search(r"[\x00-\x20]", value):
        return None
    try:
        u = urlsplit(value)
        allowed = (domain, "www." + domain)
        # Check that the link is secure and from the allowed site
        if u.scheme == "https" and u.hostname in allowed and not (u.username or u.password) and u.port in (None, 443):
            return value
    except ValueError:
        pass
    return None


# Return the value only if it is a valid number
def number(value):
    # Must be a real number that is not negative
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
        return value
    return None


# Turn one value or a list into a clean list
def values(value):
    return [clean(x) for x in value if clean(x)] if isinstance(value, list) else ([clean(value)] if clean(value) else [])


# Normalize text for comparison
def norm(value):
    return re.sub(r"[-_\s]+", " ", clean(value).casefold())


# Convert values to our standard names
def names(value, mapping):
    return list(dict.fromkeys(mapping[norm(x)] for x in values(value) if norm(x) in mapping))


# Convert a country code or name to one standard name
def country_name(value):
    return clean(canonical_country(ISO_NAMES.get(clean(value).upper(), clean(value))) or "", 100)


# Create a fixed id for a live job
def stable_id(provider, key):
    return "custom-live-" + sha256(f"{provider}:{key}".encode()).hexdigest()[:32]


# Build the status report of a job source
def status(name, source_url, state="ok", **kwargs):
    return {"name": name, "status": state, "fetched_at": None, "cache_age_seconds": None if state == "not_applicable" else 0,
            "fetched_count": 0, "eligible_count": 0, "truncated": False, "message": "",
            "source_url": source_url, **kwargs}


# Error raised when a job source fails
class FeedError(Exception):
    pass


# Download JSON from a job source safely
def request_json(url, params):
    # Fixed, documented HTTPS endpoints only. No credential headers, no redirect.
    with httpx.Client(timeout=httpx.Timeout(6, connect=4), follow_redirects=False,
                      headers={"Accept": "application/json", "User-Agent": "CareerPilot/1.0 (personal career discovery)"}) as client:
        with client.stream("GET", url, params=params) as response:
            # The request was not successful
            if response.status_code != 200:
                # Too many requests were sent
                if response.status_code == 429:
                    raise FeedError("Rate limited; wait before retrying.")
                raise FeedError(f"Provider HTTP {response.status_code}.")
            # Accept only a JSON answer
            if "json" not in response.headers.get("content-type", "").casefold():
                raise FeedError("Provider did not return JSON.")
            raw = bytearray()
            for chunk in response.iter_bytes():
                raw.extend(chunk)
                # Stop if the answer is too large
                if len(raw) > MAX_BYTES:
                    raise FeedError("Provider response exceeded the safe size limit.")
    import json
    data = json.loads(raw)
    # Stop if the answer has the wrong format
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list) or data.get("success") is False:
        raise FeedError("Provider returned an unexpected feed format.")
    return data


# Get the job type to search for
def wanted_type(kind, employment_type):
    return "contract" if kind == "freelance" else employment_type


# Check that a job matches the search filters
def acceptable(types, levels, title, role_title, kind, employment_type, experience_level):
    # The title does not match
    if role_title and not title_matches(title, role_title):
        return False
    constraint = wanted_type(kind, employment_type)
    # The job type does not match
    if constraint and constraint not in types:
        return False
    # Freelance search needs a contract job
    if kind == "freelance" and "contract" not in types:
        return False
    # Employment search skips contract-only jobs
    if kind == "employment" and not employment_type and types == ["contract"]:
        return False
    # The experience level does not match
    if experience_level and experience_level not in levels:
        return False
    return True


# Build one job record in our standard format
def common_row(provider, key, title, company, location, countries, types, levels, description,
               source_url, application_url, published, expires, minimum, maximum, currency, salary_period):
    return {
        "id": stable_id(provider, key), "title": title, "company": company,
        "location": location, "country": countries[0] if len(countries) == 1 and countries[0] not in ("Worldwide", "Unknown") else None,
        "eligible_locations": countries, "remote": True, "employment_type": types[0] if types else None,
        "experience_level": levels[0] if levels else None, "employment_types": types, "experience_levels": levels,
        "description": description, "category": categorize(title), "source": provider,
        "source_url": source_url, "application_url": application_url,
        "published_at": published, "expires_at": expires,
        "salary_min": number(minimum), "salary_max": number(maximum),
        "currency": clean(currency, 8) or None, "salary_period": clean(salary_period, 40) or None,
        "kind": "freelance" if "contract" in types else "employment",
        "status": "listed", "fetched_at": None,
    }


# Convert one Himalayas job to our format
def normalize_himalayas(raw, title, country, kind, employment_type, experience_level):
    # Skip an invalid item
    if not isinstance(raw, dict):
        return None
    name = clean(raw.get("title"), 200)
    company = clean(raw.get("companyName"), 200)
    url = https_url(raw.get("guid"), "himalayas.app")
    apply = https_url(raw.get("applicationLink"), "himalayas.app")
    # Skip an incomplete job
    if not name or not company or not url or not apply:
        return None
    expires = stamp(raw.get("expiryDate"))
    # Skip an expired job
    if expired(expires):
        return None
    types = names(raw.get("employmentType"), TYPE_NAMES)
    levels = names(raw.get("seniority"), LEVEL_NAMES)
    # Skip a job that does not match the filters
    if not acceptable(types, levels, name, title, kind, employment_type, experience_level):
        return None
    # Empty array explicitly means worldwide. Missing/unknown field is not worldwide.
    restrict = raw.get("locationRestrictions")
    # The location data is not valid
    if not isinstance(restrict, list):
        countries = []
    else:
        countries = list(dict.fromkeys(country_name(x) for x in values(restrict)))
        # No restriction means the job is open worldwide
        if not restrict:
            countries = ["Worldwide"]
    # Skip a job not open to the selected country
    if country and "Worldwide" not in countries and country.casefold() not in {x.casefold() for x in countries}:
        return None
    row = common_row("Himalayas", url, name, company,
                     "Worldwide" if countries == ["Worldwide"] else ", ".join(countries) or "Location not specified",
                     countries, types, levels, plain(raw.get("description") or raw.get("excerpt")),
                     url, apply, stamp(raw.get("pubDate")), expires, raw.get("minSalary"), raw.get("maxSalary"),
                     raw.get("currency"), raw.get("salaryPeriod"))
    # Mark it as a regular job
    if kind == "employment" and any(t != "contract" for t in types) and employment_type != "contract":
        row["kind"] = "employment"
        row["employment_type"] = next(t for t in types if t != "contract")
    # Show the type the user searched for
    if employment_type in types:
        row["employment_type"] = employment_type
    # Show the level the user searched for
    if experience_level in levels:
        row["experience_level"] = experience_level
    row["date_kind"] = "updated"  # Himalayas pubDate is the source's last-update timestamp, not initial posting.
    row["timezone_restrictions"] = [x for x in raw.get("timezoneRestrictions", []) if isinstance(x, (int,float)) and not isinstance(x,bool)] if isinstance(raw.get("timezoneRestrictions"), list) else []
    return row


# Convert a country to the Jobicy location code
def jobicy_geo(country):
    # United States code
    if country == "United States":
        return "usa"
    # United Kingdom code
    if country == "United Kingdom":
        return "uk"
    return re.sub(r"[^a-z0-9-]", "", country.casefold().replace(" ", "-"))


# Use one common name for the same place
def geo_key(value):
    value = norm(value)
    return {"usa":"united states", "us":"united states", "uk":"united kingdom",
            "anywhere":"worldwide", "worldwide":"worldwide", "global":"worldwide"}.get(value, value)


# Convert one Jobicy job to our format
def normalize_jobicy(raw, title, country, kind, employment_type, experience_level, applied_geo):
    # Skip an invalid item
    if not isinstance(raw, dict):
        return None
    name = clean(raw.get("jobTitle"), 200)
    company = clean(raw.get("companyName"), 200)
    url = https_url(raw.get("url"), "jobicy.com")
    key = raw.get("id")
    # Skip an incomplete job
    if not name or not company or not url or not isinstance(key, int) or isinstance(key, bool) or key <= 0:
        return None
    expires = stamp(raw.get("expiryDate"))
    # Skip an expired job
    if expired(expires):
        return None
    types = names(raw.get("jobTypeSlugs") or raw.get("jobType"), TYPE_NAMES)
    levels = names(raw.get("jobLevelSlugs") or raw.get("jobLevel"), LEVEL_NAMES)
    # Skip a job that does not match the filters
    if not acceptable(types, levels, name, title, kind, employment_type, experience_level):
        return None
    geo = [clean(x) for x in clean(raw.get("jobGeo"), 2000).split(",") if clean(x)]
    geographic_keys = {geo_key(x) for x in geo}
    # Jobicy can normalize a country to its supported region (e.g. Pakistan -> APAC).
    # Only accept region matching if the provider confirms that effective geo in its response.
    if country and "worldwide" not in geographic_keys:
        explicit = geo_key(country) in geographic_keys
        provider_region = bool(applied_geo and geo_key(applied_geo) in geographic_keys)
        # Skip a job not open to the selected country or region
        if not explicit and not provider_region:
            return None
    regions = {"apac","emea","latam","europe","asia","africa","americas","north america","south america"}
    country_labels = [("Worldwide" if geo_key(x) == "worldwide" else country_name(x)) for x in geo]
    row = common_row("Jobicy", str(key), name, company, ", ".join(geo) or "Location not specified",
                     country_labels, types, levels, plain(raw.get("jobDescription") or raw.get("jobExcerpt")),
                     url, url, stamp(raw.get("pubDate")), expires, raw.get("salaryMin"), raw.get("salaryMax"),
                     raw.get("salaryCurrency"), raw.get("salaryPeriod"))
    # A region is not a country, so leave the country empty
    if row["country"] and geo_key(row["country"]) in regions:
        row["country"] = None
    # Mark it as a regular job
    if kind == "employment" and any(t != "contract" for t in types) and employment_type != "contract":
        row["kind"] = "employment"
        row["employment_type"] = next(t for t in types if t != "contract")
    # Mark it as a freelance contract
    elif kind == "freelance" or employment_type == "contract":
        row["kind"] = "freelance"
        row["employment_type"] = "contract"
    # Show the type the user searched for
    if employment_type in types and kind != "freelance":
        row["employment_type"] = employment_type
    # Show the level the user searched for
    if experience_level in levels:
        row["experience_level"] = experience_level
    row["date_kind"] = "published"
    # Warn that the source searched a wider region
    if country and applied_geo and geo_key(applied_geo) != geo_key(country):
        row["eligibility_note"] = f"Jobicy maps the selected country to {applied_geo.upper()}; check the listing's regional and work-authorization terms."
    return row


# Turn an error into a short safe message
def fail_message(exc):
    # Our own error message is safe to show
    if isinstance(exc, FeedError):
        return str(exc)
    # The source took too long
    if isinstance(exc, httpx.TimeoutException):
        return "Provider timed out."
    # The connection failed
    if isinstance(exc, httpx.HTTPError):
        return "Provider connection failed."
    return "Provider feed could not be read."


# Get jobs from Himalayas
def fetch_himalayas(title, country, kind, employment_type, experience_level):
    name, doc = "Himalayas", HIMALAYAS_DOC
    rows, fetched, truncated, total, pages, error = [], 0, False, None, 0, None
    params = {"page": 1, "sort": "recent"}
    # Add the job title to the search
    if title:
        params["q"] = title
    # Add the country to the search
    if country:
        params["country"] = ISO.get(country, country)
    # Add the job type to the search
    if wanted_type(kind, employment_type) in H_TYPES:
        params["employment_type"] = H_TYPES[wanted_type(kind, employment_type)]
    # Add the experience level to the search
    if experience_level in H_LEVELS:
        params["seniority"] = H_LEVELS[experience_level]
    for page in range(1, MAX_PAGES + 1):
        try:
            data = request_json(HIMALAYAS, dict(params, page=page))
        except (httpx.HTTPError, FeedError, ValueError) as exc:
            error = fail_message(exc)
            break
        pages += 1
        raw = data["jobs"]
        fetched += len(raw)
        # Save the total count if it is valid
        if isinstance(data.get("totalCount"), int) and data["totalCount"] >= 0:
            total = data["totalCount"]
        rows.extend(row for item in raw if (row := normalize_himalayas(item, title, country, kind, employment_type, experience_level)))
        # Stop when all results have been read
        if not raw or (total is not None and fetched >= total):
            truncated = False
            break
        truncated = bool(total is None or fetched < total)
    state = "partial" if error and pages else "unavailable" if error else "ok"
    out = status(name, doc, state, fetched_at=now().isoformat() if pages else None, fetched_count=fetched,
                 eligible_count=len(rows), truncated=truncated or bool(error and pages),
                 message=error or ("Provider results are cached upstream; only retrieved eligible results are counted."),
                 provider_total_count=total)
    return rows, out


# Get jobs from Jobicy
def fetch_jobicy(title, country, kind, employment_type, experience_level):
    name, doc = "Jobicy", JOBICY_DOC
    rows, fetched, pages, error, truncated = [], 0, 0, None, False
    params = {"count": 50}
    # Add the job title to the search
    if len(title) >= 2:
        params["tag"] = title
        params["order"] = "match"
    # Add the country to the search
    if country:
        slug = jobicy_geo(country)
        # Use the country only if a code exists
        if slug:
            params["geo"] = slug
    # Add the job type to the search
    if wanted_type(kind, employment_type) in J_TYPES:
        params["type"] = J_TYPES[wanted_type(kind, employment_type)]
    # Add the experience level to the search
    if experience_level in J_LEVELS:
        params["level"] = J_LEVELS[experience_level]
    for _ in range(MAX_PAGES):
        try:
            data = request_json(JOBICY, params)
        except (httpx.HTTPError, FeedError, ValueError) as exc:
            error = fail_message(exc)
            break
        pages += 1
        raw = data["jobs"]
        fetched += len(raw)
        applied = data.get("appliedFilters") if isinstance(data.get("appliedFilters"), dict) else {}
        applied_geo = clean(applied.get("geo")) if country and "geo" in params else ""
        rows.extend(row for item in raw if (row := normalize_jobicy(item, title, country, kind, employment_type,
                                                                    experience_level, applied_geo)))
        cursor = data.get("nextCursor")
        truncated = isinstance(cursor, str) and bool(cursor)
        # Stop when there are no more pages
        if not truncated:
            break
        params = dict(params, cursor=cursor)
    state = "partial" if error and pages else "unavailable" if error else "ok"
    out = status(name, doc, state, fetched_at=now().isoformat() if pages else None, fetched_count=fetched,
                 eligible_count=len(rows), truncated=truncated or bool(error and pages),
                 message=error or "Seven-day public feed with a three-hour publication delay; no global total is supplied.",
                 provider_total_count=None)
    return rows, out


# Reuse a recent search result instead of asking the source again
def cached_fetch(provider, title, country, kind, employment_type, experience_level, remote):
    key = (provider.__name__, title.casefold(), country.casefold(), kind, employment_type, experience_level, remote)
    t = time.monotonic()
    with _cache_lock:
        record = _cache.get(key)
        # This search is already in the cache
        if record:
            created, rows, meta = record
            ttl = CACHE_TTL if meta["status"] in ("ok", "cached", "not_applicable") else 60
            # The cached result is still fresh
            if t - created < ttl:
                _cache.move_to_end(key)
                visible = [dict(x) for x in rows if not expired(x.get("expires_at"))]
                return visible, dict(meta, eligible_count=len(visible),
                    status="cached" if meta["status"] in ("ok", "cached") else meta["status"],
                    cache_age_seconds=(meta.get("cache_age_seconds") or 0) + int(t-created) if meta.get("fetched_at") else None)
    args = (title, country, kind, employment_type, experience_level)
    rows, meta = provider(*args, remote=remote) if "remote" in signature(provider).parameters else provider(*args)
    rows = [dict(row, fetched_at=meta.get("fetched_at")) for row in rows if not expired(row.get("expires_at"))
            and (remote is None or row.get("remote") is remote)]
    meta = dict(meta, eligible_count=len(rows))
    # Nothing was fetched, so clear the fetch time
    if meta["status"] == "not_applicable" or (meta["status"] == "unavailable" and not meta["fetched_count"]):
        meta["fetched_at"] = None
        meta["cache_age_seconds"] = None
    with _cache_lock:
        _cache[key] = (time.monotonic(), rows, meta)
        _cache.move_to_end(key)
        while len(_cache) > CACHE_LIMIT:
            _cache.popitem(last=False)
    return [dict(x) for x in rows], dict(meta)


# Check that a job link is safe to open
def secure_listing_link(value):
    # Reject invalid or very long links
    if not isinstance(value, str) or len(value) > 2000 or re.search(r"[\x00-\x20]", value):
        return False
    try:
        u = urlsplit(value)
        return bool(u.scheme == "https" and u.hostname and not (u.username or u.password)
                    and u.port in (None, 443))
    except ValueError:
        return False


# Remove repeated jobs
def dedupe(rows):
    seen_ids, seen_urls, seen_labels = set(), set(), {}
    merged = []
    for row in rows:
        # Jooble supplies only the listing page, so a missing apply link is fine; an unsafe one is not.
        apply = row.get("application_url")
        # Skip jobs with unsafe links
        if not secure_listing_link(row.get("source_url")) or (apply is not None and not secure_listing_link(apply)):
            continue
        u = urlsplit(row["source_url"])
        try:
            query = tuple(sorted((k, v) for k, v in parse_qsl(u.query, keep_blank_values=True, max_num_fields=200)
                                 if not k.casefold().startswith("utm_") and k.casefold() not in
                                 {"gclid", "fbclid", "msclkid", "gh_src", "lever-source", "trk"}))
        except ValueError:
            query = (("raw", u.query),)
        # Meaningful query IDs may distinguish two vacancies on the same endpoint.
        url = (u.hostname, u.path.rstrip("/"), query)
        label = (norm(row["title"]), norm(row["company"]), norm(row["location"]))
        same_cross_source = all(label) and label in seen_labels and row.get("source") not in seen_labels[label]
        # Skip a job that was already added
        if row["id"] in seen_ids or url in seen_urls or same_cross_source:
            continue
        seen_ids.add(row["id"])
        seen_urls.add(url)
        seen_labels.setdefault(label, set()).add(row.get("source"))
        merged.append(row)
    return merged


# Score live jobs against the resume
def score_local(rows, text):
    # Extract skills and rank entirely locally, with existing fitted TF-IDF/skill formula.
    extractor = get_extractor()
    for row in rows:
        explicit = [extractor.canonical(skill) for skill in values(row.get("required"))]
        detected = extractor.names((row.get("title") or "") + "\n" + (row.get("description") or ""), include_soft=False)
        row["required"] = list({x.casefold():x for x in [*explicit, *detected]}.values())[:100]
        row.update(matched=[], missing=[], coverage_pct=None, similarity_pct=None, match_pct=None, cluster=None)
    # Nothing to score without a resume or jobs
    if not (text and text.strip() and rows):
        return None
    try:
        index = get_index()
        have = set(extractor.names(text))
        matrix = index.vectorizer.transform([job_text(row["title"], row["description"], row["required"]) for row in rows])
        resume = index.vectorizer.transform([text])
        sims = np.clip((matrix @ resume.T).toarray().ravel(), 0, 1)
        query, _, best = index.text_query(text)
        texts = np.clip(np.asarray(matrix @ query).ravel() / best, 0, 1)
        for row, sim, text_score in zip(rows, sims, texts):
            req = row["required"]
            matched = [skill for skill in req if skill in have]
            missing = [skill for skill in req if skill not in have]
            coverage = len(matched) / len(req) if req else None
            skill = index.weighted_coverage(matched, req)
            final = float(hybrid_score([skill], [text_score],
                                       settings.w_skill, settings.w_tfidf)[0])
            row.update(matched=matched, missing=missing, coverage_pct=round(100*coverage, 2) if coverage is not None else None,
                       similarity_pct=round(100*float(sim), 2), text_pct=round(100*float(text_score), 2),
                       skill_pct=round(100*skill, 2) if req else None, match_pct=round(100*final, 2))
        return None
    except (ValueError, RuntimeError, OSError):
        return "Local matching was unavailable; listings remain visible without scores."


# List all job sources
def providers():
    # optional module, callable, source label, public docs, remote-only
    result = [(fetch_himalayas, "Himalayas", HIMALAYAS_DOC, True),
              (fetch_jobicy, "Jobicy", JOBICY_DOC, True)]
    from importlib import import_module
    for module, function, name, doc, remote_only in (
        ("wwr_jobs", "fetch_wwr", "We Work Remotely", "https://weworkremotely.com/remote-job-rss-feed", True),
        ("wordpress_jobs", "fetch_wordpress", "WordPress Jobs", "https://jobs.wordpress.net/", False),
        ("remoteok_feed", "fetch_remoteok", "Remote OK", "https://remoteok.com/faq", True),
        ("arbeitnow_feed", "fetch_arbeitnow", "Arbeitnow", "https://www.arbeitnow.com/blog/job-board-api", False),
        ("ats_feeds", "fetch_greenhouse", "Greenhouse", "https://developers.greenhouse.io/job-board.html", False),
        ("ats_feeds", "fetch_lever", "Lever", "https://github.com/lever/postings-api", False),
        ("ats_feeds", "fetch_smartrecruiters", "SmartRecruiters", "https://developers.smartrecruiters.com/", False),
        ("remotive_jobs", "fetch_remotive", "Remotive", "https://remotive.com/remote-jobs/api", True),
        ("keyed_jobs", "fetch_jooble", "Jooble", "https://jooble.org/api/about", False),
        ("keyed_jobs", "fetch_usajobs", "USAJOBS", "https://developer.usajobs.gov/", False),
    ):
        try:
            result.append((getattr(import_module("app.services." + module), function), name, doc, remote_only))
        except (ImportError, AttributeError):
            pass
    return result


# Search all job sources together and merge the results
def search(title="", country="", kind="employment", remote=None, employment_type=None,
           experience_level=None, page=1, page_size=20, text=None):
    title, country = clean(title, 120), country_name(country)
    # Freelance search means contract jobs
    if kind == "freelance":
        employment_type = "contract"  # distinct contract-project tab
    rows, metadata = [], []
    functions = providers()
    with ThreadPoolExecutor(max_workers=max(1, min(8, len(functions)))) as executor:
        tasks = []
        for function, name, doc, remote_only in functions:
            # Skip remote-only sources when the user wants non-remote jobs
            if remote is False and remote_only:
                metadata.append(status(name, doc, "not_applicable", message="Remote-only feed."))
            else:
                future = executor.submit(cached_fetch, function, title, country, kind, employment_type,
                                         experience_level, remote)
                tasks.append((future, name, doc))
        for future, name, doc in tasks:
            try:
                received, info = future.result()
                rows.extend(received)
                metadata.append(info)
            except (httpx.HTTPError, FeedError, ValueError, OSError, TypeError, KeyError) as exc:
                metadata.append(status(name, doc, "unavailable", message=fail_message(exc)))
    rows = dedupe(rows)
    score_note = score_local(rows, text)
    # Consistent ordering across pagination. CV-free search sorted by most recently supplied date.
    rows.sort(key=lambda row: (row["match_pct"] is not None, row["match_pct"] or 0,
                               row.get("published_at") or "", row["id"]), reverse=True)
    total = len(rows)
    offset = (page - 1) * page_size
    partial = any(m["status"] in ("unavailable", "partial") or m["truncated"] for m in metadata)
    run_status = {m["name"]: m["status"] for m in metadata}
    integrations = []
    for item in INTEGRATIONS:
        entry = dict(item)
        # Show the result of the last search for this source
        if item["name"] in run_status:
            entry["last_search_status"] = run_status[item["name"]]
            # The API key works, so mark the source as configured
            if item["status"] in ("api_key_required", "configuration_required") and run_status[item["name"]] in ("ok", "cached", "partial"):
                entry["status"] = "configured"
        integrations.append(entry)
    return {
        "jobs": rows[offset:offset+page_size], "providers": metadata, "total_results": total,
        "page": page, "page_size": page_size, "has_more": offset+page_size < total,
        "partial": partial, "integrations": integrations, "score_note": score_note,
        "notice": "Counts cover retrieved, deduplicated listings only, not the global market. Public feeds may be delayed; confirm availability and eligibility on the original listing. Extracted skills and match scores are estimates, not hiring probability. Contract roles are freelance/contract engagements, not general marketplace gigs.",
    }
