"""Read current explicit project/contract listings from WordPress Jobs' official RSS.

Source: https://jobs.wordpress.net/job_category/development/ and /support/.
The open RSS links are provided by the publisher. No browser scraping, account,
personal search terms, or CV data are sent. The feed omits most custom fields,
so only explicit freelance wording and geography are used; unknowns stay unknown.
"""
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from app.services.job_filters import canonical_country, normalized, posting_country, title_matches
from app.services.skill_extractor import strip_identifiers

HOME = "https://jobs.wordpress.net/"
FEEDS = tuple(f"{HOME}job_category/{category}/feed/" for category in ("development", "support"))
NAME = "WordPress Jobs"
MAX_FEED_BYTES = 2_000_000
CONTENT = "{http://purl.org/rss/1.0/modules/content/}encoded"
PROJECT = re.compile(
    r"\b(?:freelance(?:r|rs)?|project[- ]based|fixed[- ]price project|short[- ]term project|"
    r"one[- ]time project|independent contractor|(?:paid |ongoing )?contract (?:role|work|with)|"
    r"contractor position)\b", re.I
)
EMPLOYEE_TITLE = re.compile(r"\b(?:full[- ]time|part[- ]time)\b", re.I)
GLOBAL = re.compile(r"\b(?:work from anywhere in the world|fully remote worldwide|"
                    r"open to applicants worldwide|applicants from anywhere in the world|"
                    r"remote worldwide|worldwide remote)\b", re.I)
CANADIAN_PROVINCES = {
    "ontario", "quebec", "british columbia", "alberta", "manitoba", "saskatchewan",
    "new brunswick", "nova scotia", "newfoundland and labrador", "prince edward island",
}


# Converts HTML to plain text
class _PlainText(HTMLParser):
    BLOCKS = {"p", "br", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "table", "tr"}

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
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    # Handle a closing HTML tag
    def handle_endtag(self, tag):
        # Script or style content has ended
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        # End the line after block tags
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    # Collect the visible text
    def handle_data(self, data):
        # Keep the text only if it is not hidden
        if not self.hidden:
            self.parts.append(data)


# Convert HTML to clean plain text
def _plain(html):
    parser = _PlainText()
    parser.feed(html or "")
    return "\n".join(line for line in (" ".join(line.split()) for line in "".join(parser.parts).splitlines()) if line)


# Read the value after a label such as "Budget:"
def _label(text, name):
    hit = re.search(rf"(?im)^\s*{re.escape(name)}\s*:\s*([^\n]+)", text)
    return hit.group(1).strip() if hit else ""


# Accept only valid WordPress job links
def _source_link(value):
    try:
        u = urlsplit(value.strip())
        # Reject links from other sites or pages
        if (u.scheme != "https" or u.netloc != "jobs.wordpress.net"
                or not u.path.startswith("/job/") or len(u.path) <= len("/job/")):
            return None
        return urlunsplit((u.scheme, u.netloc, u.path, "", ""))
    except (AttributeError, ValueError):
        return None


# Convert a date to a standard format
def _date(value):
    try:
        t = parsedate_to_datetime(value)
        return t.astimezone(timezone.utc) if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, OverflowError, AttributeError):
        return None


# Find the location, country and remote status
def _geo(text):
    location = _label(text, "Location")
    place = re.sub(r"\s*\([^)]*\)\s*", "", location).strip()
    country = posting_country(place)
    # Recognize Canadian provinces
    if not country and place.split(",")[-1].strip().casefold() in CANADIAN_PROVINCES:
        country = "Canada"
    # A direct candidate requirement is stronger than generic remote wording.
    restrictions = re.findall(
        r"\bmust be (?:based|located|resident) in (?:the )?([^.;\n]{2,60})(?:[.;\n]|$)", text, re.I)
    required = next((c for value in restrictions if (c := posting_country(value.strip()))), None)
    # The required country is more important
    if required:
        country = required
    global_location = bool(GLOBAL.search(text)) or location.casefold() in ("worldwide", "anywhere in the world")
    # The job is open worldwide
    if global_location and not required and not country:
        return location or "Worldwide", None, ["Worldwide"], True
    remote = (True if place.casefold() in ("remote", "fully remote")
              or re.search(r"\b(?:fully remote role|fully remote contract|100% remote role|"
                           r"remote,? (?:short[- ]term|project[- ]based) (?:project|opportunity|contract))\b", text, re.I)
              else None)
    return location or required or None, country, [country] if country else [], remote


def _budget(text):
    """Only explicit budget label, numeric range, and identified currency."""
    value = _label(text, "Budget")
    currency = re.search(r"\b(USD|EUR|GBP|CAD|AUD|PKR|INR)\b", value, re.I)
    # No clear currency was given
    if not currency:
        return None, None, None, None
    span = re.search(r"\d[\d,]*(?:\.\d+)?(?:\s*(?:-|–|to)\s*\d[\d,]*(?:\.\d+)?)?", value, re.I)
    # No amount was given
    if not span:
        return None, None, None, None
    amounts = [float(v.replace(",", "")) for v in re.findall(r"\d[\d,]*(?:\.\d+)?", span.group())]
    # The amounts are missing or in the wrong order
    if not amounts or amounts != sorted(amounts):
        return None, None, None, None
    period = "hour" if re.search(r"\b(?:per hour|hourly)\b", value, re.I) else "project" if re.search(r"\b(?:fixed[- ]price|project)\b", value, re.I) else None
    return amounts[0], amounts[-1], currency.group().upper(), period


# Read the jobs from the RSS feed
def _rows(xml, now):
    # Block unsafe XML
    if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        raise ValueError("Unsupported RSS declaration")
    root = ET.fromstring(xml)
    channel = root.find("channel")
    # Stop if this is not a valid RSS feed
    if channel is None:
        raise ValueError("Not a valid RSS channel")
    items = channel.findall("item")
    rows = []
    for item in items:
        title = _plain(item.findtext("title"))[:120]
        link = _source_link(item.findtext("link"))
        published = _date(item.findtext("pubDate"))
        # The publisher removes posts after 21 days; a feed should not surface older posts.
        if not title or not link or not published or published > now + timedelta(days=1) or published < now - timedelta(days=21):
            continue
        text = _plain(item.findtext(CONTENT) or item.findtext("description"))
        # Skip a job without text
        if not text:
            continue
        explicit_title = bool(re.search(r"\bfreelance(?:r|rs)?\b", title, re.I))
        explicit_type = bool(re.search(r"\b(?:freelance|contract|project)\b", _label(text, "Type"), re.I))
        # Skip jobs that are not clearly freelance
        if not explicit_title and (EMPLOYEE_TITLE.search(title) or not (explicit_type or PROJECT.search(text))):
            continue
        # Skip unpaid work
        if re.search(r"\b(?:unpaid project|unpaid role|pro bono project|volunteer only)\b", text, re.I):
            continue
        location, country, eligible, remote = _geo(text)
        salary_min, salary_max, currency, period = _budget(text)
        # Job-board author/creator may be an individual username, not an employer.
        company = strip_identifiers(_label(text, "Company")).strip() or None
        rows.append({
            "id": "custom-live-" + sha256(link.encode()).hexdigest()[:24],
            "title": title, "company": company[:200] if company else None,
            "location": strip_identifiers(location).strip()[:300] if location else None, "country": country, "eligible_locations": eligible, "remote": remote,
            "employment_type": "contract", "experience_level": None,
            "description": strip_identifiers(text).strip()[:16000],
            "source": NAME, "source_url": link, "application_url": link,
            "published_at": published.isoformat(), "expires_at": None,
            "salary_min": salary_min, "salary_max": salary_max, "currency": currency,
            "salary_period": period, "kind": "freelance", "status": "listed"
        })
    return rows, len(items)


# Download an RSS feed safely
def _fetch(url):
    request = Request(url, headers={"User-Agent": "CareerPilot/1.0 RSS reader", "Accept": "application/rss+xml, application/xml"})
    with urlopen(request, timeout=6) as response:
        # Stop if the feed moved to another site
        if urlsplit(response.geturl()).netloc != "jobs.wordpress.net":
            raise ValueError("Unexpected RSS source")
        data = response.read(MAX_FEED_BYTES + 1)
        # Stop if the answer is too large
        if len(data) > MAX_FEED_BYTES:
            raise ValueError("RSS response too large")
        return data


# Get freelance jobs from WordPress Jobs
def fetch_wordpress(title, country, kind, employment_type=None, experience_level=None):
    now = datetime.now(timezone.utc)
    status = {"name": NAME, "status": "ok", "fetched_at": now.isoformat(),
              "cache_age_seconds": 0, "fetched_count": 0, "eligible_count": 0,
              "truncated": False, "message": "", "source_url": HOME}
    # This source has only freelance jobs
    if kind == "employment" or (employment_type and employment_type not in ("contract", "freelance")):
        status.update(status="not_applicable", message="This source only provides explicit freelance/contract projects.")
        return [], status
    unique, failed = {}, 0
    for url in FEEDS:
        try:
            rows, count = _rows(_fetch(url), now)
            status["fetched_count"] += count
            for row in rows:
                unique.setdefault(row["id"], row)
        except (OSError, ValueError, ET.ParseError):
            failed += 1
    wanted_country = normalized(canonical_country(country))
    eligible = [row for row in unique.values()
                if (not title.strip() or title_matches(row["title"], title))
                and (not wanted_country or "Worldwide" in row["eligible_locations"]
                     or normalized(row["country"]) == wanted_country)
                and (not experience_level or row["experience_level"] == experience_level)]
    eligible.sort(key=lambda row: (row["published_at"], row["id"]), reverse=True)
    status["eligible_count"] = len(eligible)
    status["truncated"] = len(eligible) > 50
    status["status"] = "unavailable" if failed == len(FEEDS) else "partial" if failed else "ok"
    status["message"] = (
        "Official WordPress Jobs development/support RSS. Only explicit freelance or contract wording "
        "is included. Missing geography, budget or seniority is not inferred; verify availability "
        "and eligibility at the attributed listing. "
        + ("Some feeds were unavailable." if failed and failed < len(FEEDS)
           else "Feeds unavailable; no listings could be verified." if failed else "")
    ).strip()
    return eligible[:50], status
