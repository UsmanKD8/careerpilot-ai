"""We Work Remotely public RSS integration.

Official RSS permission/attribution:
https://weworkremotely.com/remote-job-rss-feed
Listings always link back to WWR; no private API or application submission.
"""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

import httpx

from app.services.job_filters import canonical_country, normalized, title_matches

FEED_URL = "https://weworkremotely.com/remote-jobs.rss"
SOURCE_URL = "https://weworkremotely.com/remote-job-rss-feed"
NAME = "We Work Remotely"
MAX_BYTES = 5_000_000
MAX_ITEMS = 100
FLAG = re.compile(r"[\U0001F1E6-\U0001F1FF]{2}")
ALIASES = {
    "united kingdom of great britain and northern ireland": "United Kingdom",
    "korea (republic of)": "South Korea",
    "bolivia (plurinational state of)": "Bolivia",
    "moldova (republic of)": "Moldova",
    "viet nam": "Vietnam",
    "gb": "United Kingdom",
    "pk": "Pakistan",
    "ca": "Canada",
    "de": "Germany",
    "in": "India",
    "ae": "United Arab Emirates",
    "au": "Australia",
}
TYPES = {"full-time": "full_time", "full time": "full_time", "part-time": "part_time",
         "part time": "part_time", "contract": "contract", "contractor": "contract",
         "freelance": "contract", "internship": "internship", "intern": "internship",
         "temporary": "temporary", "volunteer": "volunteer"}
# Conservative explicit subsets, not a claim to exhaust every jurisdiction in each region.
REGION_COUNTRIES = {
    "usa only": {"United States"},
    "united states only": {"United States"},
    "canada only": {"Canada"},
    "uk only": {"United Kingdom"},
    "asia only": {"Pakistan", "India", "Bangladesh", "China", "Japan", "South Korea",
                  "Taiwan", "Singapore", "Malaysia", "Indonesia", "Philippines",
                  "Thailand", "Vietnam", "Sri Lanka", "Nepal", "Afghanistan",
                  "United Arab Emirates", "Saudi Arabia", "Qatar", "Oman", "Bahrain", "Kuwait",
                  "Jordan", "Lebanon", "Israel"},
    "europe only": {"United Kingdom", "Ireland", "Germany", "France", "Netherlands", "Belgium",
                    "Spain", "Italy", "Portugal", "Poland", "Switzerland", "Austria",
                    "Sweden", "Norway", "Denmark", "Finland", "Iceland", "Czechia",
                    "Greece", "Romania", "Bulgaria", "Hungary", "Slovakia", "Croatia",
                    "Slovenia", "Serbia", "Estonia", "Latvia", "Lithuania", "Ukraine"},
    "africa only": {"Kenya", "South Africa", "Nigeria", "Egypt", "Morocco", "Tunisia",
                    "Algeria", "Ghana", "Ethiopia", "Tanzania", "Uganda"},
    "latin america only": {"Mexico", "Brazil", "Argentina", "Chile", "Colombia", "Peru",
                           "Costa Rica", "Panama", "Ecuador", "Uruguay", "Paraguay", "Bolivia"},
}
REGION_COUNTRIES["emea only"] = (
    REGION_COUNTRIES["europe only"] | REGION_COUNTRIES["africa only"] |
    {"United Arab Emirates", "Saudi Arabia", "Qatar", "Oman", "Bahrain", "Kuwait",
     "Jordan", "Lebanon", "Israel"}
)


# Converts HTML to plain text
class _PlainText(HTMLParser):
    # Start with empty text
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.chunks = []
        self.hidden = 0

    # Handle an opening HTML tag
    def handle_starttag(self, tag, attrs):
        # Ignore script and style content
        if tag in {"script", "style"}:
            self.hidden += 1
        # Add a space for block tags
        elif tag in {"br", "p", "div", "li", "h1", "h2", "h3", "strong"} and not self.hidden:
            self.chunks.append(" ")

    # Handle a closing HTML tag
    def handle_endtag(self, tag):
        # Script or style content has ended
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1
        # Add a space after block tags
        elif tag in {"p", "div", "li", "h1", "h2", "h3", "strong"} and not self.hidden:
            self.chunks.append(" ")

    # Collect the visible text
    def handle_data(self, data):
        # Keep the text only if it is not hidden
        if not self.hidden:
            self.chunks.append(data)


# Convert HTML to clean plain text
def _plain(value: str) -> str:
    parser = _PlainText()
    parser.feed(value)
    return re.sub(r"\s+", " ", "".join(parser.chunks)).strip()[:16000]


# Convert a country name to one standard name
def _country(value: str) -> str:
    value = value.strip()
    return ALIASES.get(value.casefold(), canonical_country(value))


def _countries(value: str) -> list[str]:
    """WWR country values are flag-prefixed lists, including Oxford commas."""
    # No country was given
    if not value.strip():
        return []
    pieces = FLAG.split(value)
    # The list uses flags, so drop the text before the first flag
    if len(pieces) > 1:
        pieces = pieces[1:]
    else:
        pieces = re.split(r",\s*|\s+and\s+", value)
    result = []
    for piece in pieces:
        clean = re.sub(r"(?:,?\s*\band\b|,)\s*$", "", piece.strip()).strip()
        country = _country(clean)
        # Add each country only once
        if country and country not in result:
            result.append(country)
    return result


# Check whether the job is open to the selected country
def _eligibility(region: str, explicit: str, wanted: str) -> tuple[bool, list[str], str | None, str]:
    # The job lists its allowed countries
    if explicit.strip():
        countries = _countries(explicit)
        # Explicit allowlist supersedes broad region tags, even "Anywhere in the World".
        location = ", ".join(countries) if countries else "Country restrictions unspecified"
        allowed = not wanted or any(normalized(_country(c)) == normalized(wanted) for c in countries)
        return allowed, countries, countries[0] if len(countries) == 1 else None, location
    key = normalized(region)
    # Open worldwide
    if key in {"anywhere in the world", "worldwide"}:
        return True, ["Worldwide"], None, "Worldwide (as listed)"
    # Open to a region
    if key in REGION_COUNTRIES:
        allowed = not wanted or normalized(wanted) in {normalized(c) for c in REGION_COUNTRIES[key]}
        single = next(iter(REGION_COUNTRIES[key])) if len(REGION_COUNTRIES[key]) == 1 else None
        return allowed, [region], single, region
    # Missing or unfamiliar region is not worldwide eligibility.
    return not wanted, [], None, region or "Location eligibility not specified"


# Accept only valid We Work Remotely links
def _url(value: str) -> str | None:
    try:
        u = urlsplit(value.strip())
        # Check that the link is secure and from this site
        if u.scheme == "https" and u.netloc.casefold() == "weworkremotely.com" and not u.username and not u.password:
            # It must be a job page
            if u.path.startswith("/remote-jobs/"):
                return value.strip()
    except ValueError:
        pass
    return None


# Convert a date to UTC time
def _date(value: str) -> datetime | None:
    try:
        dt = parsedate_to_datetime(value)
        # Accept only a date with a timezone
        if dt.tzinfo is not None:
            return dt.astimezone(timezone.utc)
    except (ValueError, TypeError, OverflowError):
        pass
    return None


# Find the experience level from the job title
def _level(title: str) -> str | None:
    # Only an explicit seniority word in the actual job title, not the description.
    words = normalized(title)
    # Internship
    if re.search(r"\b(?:internship|intern)\b", words): return "internship"
    # Entry level
    if re.search(r"\b(?:entry[- ]level|junior)\b", words): return "entry"
    # Associate level
    if re.search(r"\bassociate\b", words): return "associate"
    # Mid or senior level
    if re.search(r"\b(?:senior|mid[- ]level|mid[- ]senior)\b", words): return "mid-senior"
    # Director level
    if re.search(r"\bdirector\b", words): return "director"
    # Executive level
    if re.search(r"\bexecutive\b", words): return "executive"
    return None


# Download the We Work Remotely feed
def _download_feed() -> bytes:
    # No CV/query sent to provider, no redirect to other endpoints, bounded RSS body.
    with httpx.Client(timeout=8, follow_redirects=False,
                      headers={"Accept": "application/rss+xml, application/xml"}) as client:
        with client.stream("GET", FEED_URL) as response:
            response.raise_for_status()
            chunks, length = [], 0
            for chunk in response.iter_bytes():
                length += len(chunk)
                # Stop if the answer is too large
                if length > MAX_BYTES:
                    raise ValueError("RSS response exceeded the maximum supported size")
                chunks.append(chunk)
    return b"".join(chunks)


def fetch_wwr(title: str, country: str, kind: str, employment_type: str | None,
              experience_level: str | None) -> tuple[list[dict], dict]:
    """Read WWR's public RSS and apply conservative local filters."""
    now = datetime.now(timezone.utc)
    status = {"name": NAME, "status": "unavailable", "fetched_at": None,
              "cache_age_seconds": 0, "fetched_count": 0, "eligible_count": 0,
              "truncated": False, "message": "", "source_url": SOURCE_URL}
    try:
        data = _download_feed()
        # Block unsafe XML
        if re.search(br"<!DOCTYPE|<!ENTITY", data, re.I):
            raise ValueError("Unsafe XML declaration")
        channel = ET.fromstring(data).find("channel")
        # Stop if this is not a valid RSS feed
        if channel is None:
            raise ValueError("Invalid RSS channel")
        items = channel.findall("item")
    except (httpx.HTTPError, ET.ParseError, ValueError):
        status["message"] = "Public RSS feed unavailable; no listings were invented."
        return [], status

    status.update(status="ok", fetched_at=now.isoformat(), fetched_count=min(len(items), MAX_ITEMS),
                  truncated=True,
                  message="Public RSS snapshot, up to 100 latest category listings, not total WWR vacancies. Eligibility and seniority use available source metadata.")
    wanted = _country(country)
    requested_type = normalized(employment_type).replace("-", "_").replace(" ", "_")
    jobs: list[dict] = []
    seen = set()
    for item in items[:MAX_ITEMS]:
        # Read one field of the feed item
        def field(name):
            return (item.findtext(name) or "").strip()
        raw_title = field("title")
        company, sep, role = raw_title.partition(":")
        # The title has no company name
        if not sep:
            company, role = "", raw_title
        company, role = company.strip(), role.strip()
        link = _url(field("link")) or _url(field("guid"))
        guid = _url(field("guid")) or link
        # Skip an incomplete job
        if not role or not link or not guid:
            continue
        key = urlsplit(guid).path.rstrip("/")
        # Skip a repeated job
        if key in seen:
            continue
        # Skip a title that does not match
        if title.strip() and not title_matches(role, title):
            continue
        expiry = _date(field("expires_at"))
        # Skip an expired job
        if expiry and expiry <= now:
            continue
        raw_type = field("type")
        job_type = TYPES.get(normalized(raw_type))
        job_kind = "freelance" if job_type == "contract" else "employment"
        # Skip a job of another type
        if kind != job_kind or (requested_type and job_type != requested_type):
            continue
        level = _level(role)
        # Skip a job of another experience level
        if normalized(experience_level) and level != normalized(experience_level):
            continue
        eligible, allowed_locations, one_country, location = _eligibility(field("region"), field("country"), wanted)
        # Skip a job not open to the selected country
        if not eligible:
            continue
        desc = _plain(field("description"))
        published = _date(field("pubDate"))
        seen.add(key)
        skills = [re.sub(r"^and\s+", "", s.strip(), flags=re.I) for s in field("skills").split(",") if s.strip()]
        skills = [s for s in skills if normalized(s) not in {"full time", "full-time", "contract", "english", "part-time", "part time"}]
        jobs.append({
            "id": "custom-live-" + sha256(("wwr:" + key).encode()).hexdigest()[:40],
            "title": role, "company": company or None, "location": location,
            "country": one_country, "eligible_locations": allowed_locations, "remote": True,
            "employment_type": job_type, "experience_level": level,
            "description": desc, "category": field("category") or None,
            "required": skills, "source": NAME, "source_url": link, "application_url": link,
            "published_at": published.isoformat() if published else None,
            "expires_at": expiry.isoformat() if expiry else None,
            "salary_min": None, "salary_max": None, "currency": None, "salary_period": None,
            "kind": job_kind, "status": "listed", "fetched_at": now.isoformat(),
        })
    status["eligible_count"] = len(jobs)
    return jobs, status

