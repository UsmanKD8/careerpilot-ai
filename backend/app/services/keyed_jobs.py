"""Optional official provider adapters. No key is supplied, requested, or stored by this app.

Jooble: https://help.jooble.org/en/support/solutions/articles/60001448238
USAJOBS: https://developer.usajobs.gov/api-reference/get-api-search
USAJOBS terms: https://developer.usajobs.gov/guides/terms-of-service

Configure ONLY after obtaining applicable provider permission and reviewing terms.
Jooble uses per-market keys: CAREERPILOT_JOOBLE_KEY_PK, _US, _GB, _DE.
USAJOBS requires CAREERPILOT_USAJOBS_KEY and CAREERPILOT_USAJOBS_EMAIL
(the registration email). No provider receives CV text. The application never
uses application-submission APIs. Search caches are maintained by the caller.

Adzuna is intentionally not wired: its current terms require specific visual
attribution and a suitable license for publication of derived vacancy statistics.
See https://developer.adzuna.com/docs/terms_of_service before implementing it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
import json
import math
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app.services.job_filters import canonical_country, title_matches
from app.utils.dataset import categorize

JOOBLE_DOC = "https://help.jooble.org/en/support/solutions/articles/60001448238"
USAJOBS_DOC = "https://developer.usajobs.gov/api-reference/get-api-search"
JOOBLE_MARKETS = {
    "Pakistan": ("PK", "pk.jooble.org"),
    "United States": ("US", "jooble.org"),
    "United Kingdom": ("GB", "uk.jooble.org"),
    "Germany": ("DE", "de.jooble.org"),
}
USAJOBS_ENDPOINT = "https://data.usajobs.gov/api/Search"
MAX_BYTES = 6 * 1024 * 1024
PAGE_SIZE = 25
TIMEOUT = 7.0
TYPES = {
    "full time": "full_time", "part time": "part_time",
    "contract": "contract", "contractor": "contract",
    "freelance": "contract", "temporary": "temporary",
    "internship": "internship", "volunteer": "volunteer",
}
COUNTRY_ALIASES = {"US": "United States", "USA": "United States", "GB": "United Kingdom", "UK": "United Kingdom"}


# Current time in UTC
def _now():
    return datetime.now(timezone.utc)


# Build the status report of a job source
def _status(name, doc, state, **kwargs):
    return dict(name=name, source_url=doc, status=state, fetched_at=None,
                cache_age_seconds=0, fetched_count=0, eligible_count=0,
                truncated=False, message="", provider_total_count=None) | kwargs


class _SafeError(Exception):
    """Message is constructed locally and contains no secret URLs."""


# Blocks redirects so the API key cannot leak
class _NoRedirect(HTTPRedirectHandler):
    # Refuse every redirect
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _send(url, *, params=None, payload=None, headers=None):
    """Bounded HTTPS request; no redirects or URL/key logging.

    urllib rather than HTTPX here avoids HTTPX's INFO request-URL logger,
    because Jooble authenticates using a key in the URL path.
    """
    # Add the search parameters to the URL
    if params:
        url += "?" + urlencode(params)
    try:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = Request(url, data=body, headers={"Accept": "application/json", **(headers or {})},
                      method="POST" if body is not None else "GET")
        with build_opener(_NoRedirect()).open(req, timeout=TIMEOUT) as response:
            # Accept only a JSON answer
            if "json" not in response.headers.get("Content-Type", "").casefold():
                raise _SafeError("Provider did not return JSON.")
            data = response.read(MAX_BYTES + 1)
        # Stop if the answer is too large
        if len(data) > MAX_BYTES:
            raise _SafeError("Provider response exceeded size limit.")
        parsed = json.loads(data)
        # The answer must be a JSON object
        if not isinstance(parsed, dict):
            raise _SafeError("Unexpected provider response.")
        return parsed
    except HTTPError as exc:
        # Neither exc URL/body nor exception text is logged or disclosed.
        if exc.code in (401, 403):
            raise _SafeError("Provider authentication failed.") from None
        # Too many requests were sent
        if exc.code == 429:
            raise _SafeError("Provider rate limit reached.") from None
        raise _SafeError(f"Provider HTTP {exc.code}.") from None
    except (URLError, OSError, TimeoutError, ValueError, TypeError):
        raise _SafeError("Provider connection or response failed.") from None


# Clean spaces and limit the text length
def _clean(s, size=500):
    return re.sub(r"\s+", " ", s).strip()[:size] if isinstance(s, str) else ""


# Converts HTML to plain text
class _Plain(HTMLParser):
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
        # Add a space for block tags
        elif tag in ("div", "p", "br", "li", "h2", "h3"):
            self.parts.append(" ")

    # Handle a closing HTML tag
    def handle_endtag(self, tag):
        # Script or style content has ended
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        # Add a space after block tags
        elif tag in ("div", "p", "li"):
            self.parts.append(" ")

    # Collect the visible text
    def handle_data(self, data):
        # Keep the text only if it is not hidden
        if not self.hidden:
            self.parts.append(data)


# Convert HTML to clean plain text
def _plain(s):
    # Return empty text if the value is not text
    if not isinstance(s, str):
        return ""
    parser = _Plain()
    try:
        parser.feed(s[:80000])
        return _clean("".join(parser.parts), 16000)
    except ValueError:
        return ""


# Accept only safe links from the allowed sites
def _url(s, hosts, prefixes):
    # Reject invalid or very long links
    if not isinstance(s, str) or len(s) > 4000 or re.search(r"[\x00-\x20]", s):
        return None
    try:
        u = urlsplit(s)
        # Check that the link is secure and from an allowed site
        if (u.scheme == "https" and u.hostname in hosts and u.port in (None, 443)
                and not u.username and not u.password
                and any(u.path.casefold().startswith(prefix.casefold()) for prefix in prefixes)):
            return s
    except ValueError:
        pass
    return None


# Convert a date to a standard format
def _stamp(value):
    # Ignore a value that is not text
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result.astimezone(timezone.utc).isoformat() if result.tzinfo else None
    except (ValueError, OverflowError):
        return None


# Convert a value to a valid number
def _number(value):
    try:
        n = float(value)
        return n if not isinstance(value, bool) and math.isfinite(n) and n >= 0 else None
    except (ValueError, TypeError):
        return None


# Return the total count if it is valid
def _total(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


# Normalize text for comparison
def _norm(s):
    return re.sub(r"[-_\s]+", " ", _clean(s).casefold())


# Convert the job type to a standard value
def _type(s):
    return TYPES.get(_norm(s))


# Check that the job matches the search
def _acceptable(title, desired, types, kind, employment_type):
    return ((not desired or title_matches(title, desired))
            and (not employment_type or employment_type in types)
            and (kind != "freelance" or "contract" in types)
            and not (kind == "employment" and not employment_type and types == ["contract"]))


# Build one job record in our standard format
def _row(provider, key, title, company, location, countries, types, description,
         url, apply, published, expires, fetched_at, kind, note, remote=None,
         minimum=None, maximum=None, currency=None, salary_period=None):
    return {
        "id": "custom-live-" + sha256(f"{provider}:{key}".encode()).hexdigest()[:32],
        "title": title, "company": company or None, "location": location or None,
        "country": countries[0] if len(countries) == 1 else None,
        "eligible_locations": countries, "eligibility_note": note,
        "remote": remote, "employment_type": types[0] if types else None, "experience_level": None,
        "employment_types": types, "experience_levels": [],
        "description": description, "category": categorize(title), "source": provider,
        "source_url": url, "application_url": apply, "published_at": published,
        "expires_at": expires, "salary_min": minimum, "salary_max": maximum,
        "currency": currency, "salary_period": salary_period, "kind": kind,
        "status": "listed", "fetched_at": fetched_at,
    }


# Return no jobs with the reason the source was skipped
def _not_configured(name, doc, message):
    return [], _status(name, doc, "not_applicable", message=message)


# Return no jobs with a safe error message
def _failure(name, doc, exc):
    # Only an exception created by this module may be displayed.
    return [], _status(name, doc, "unavailable", message=str(exc) if isinstance(exc, _SafeError) else "Provider response could not be read.")


# Get jobs from the Jooble API
def fetch_jooble(title="", country="", kind="employment", employment_type=None, experience_level=None, remote=None):
    name, doc = "Jooble", JOOBLE_DOC
    selected = canonical_country(country) if country else ""
    market = JOOBLE_MARKETS.get(selected)
    # Jooble needs a title and a supported country
    if not market or not title.strip():
        return _not_configured(name, doc, "Jooble needs a title and supported country (Pakistan, US, UK or Germany), with a separate regional key.")
    # Skip Jooble for filters it does not support
    if experience_level or remote is not None:
        return _not_configured(name, doc, "Jooble does not supply reliable seniority or remote-work metadata for these filters.")
    code, host = market
    key = os.environ.get("CAREERPILOT_JOOBLE_KEY_" + code)
    # Skip Jooble if the API key is not set
    if not key:
        return _not_configured(name, doc, "Jooble regional API key is not configured.")
    # Jooble keys are UUIDs: accept one pasted with its API address or extra text around it.
    found = re.search(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", key, re.I)
    key = found.group(0) if found else key.strip()
    # A slash/question mark in the key cannot change the fixed origin or path.
    try:
        data = _send(f"https://{host}/api/{quote(key, safe='')}",
                     payload={"keywords": title, "location": selected, "page": 1,
                              "ResultOnPage": PAGE_SIZE, "companysearch": False},
                     headers={"Content-Type": "application/json"})
        entries = data.get("jobs")
        # The answer must contain a list of jobs
        if not isinstance(entries, list):
            raise _SafeError("Unexpected Jooble response.")
    except Exception as exc:
        return _failure(name, doc, exc)
    stamp = _now().isoformat()
    rows = []
    for item in entries[:PAGE_SIZE]:
        # Skip invalid items
        if not isinstance(item, dict):
            continue
        label = _clean(item.get("title"), 200)
        key_id = item.get("id")
        url = _url(item.get("link"), {host, "www." + host}, ("/jdp/",))
        role = _type(item.get("type"))
        types = [role] if role else []
        # Skip jobs that are incomplete or do not match
        if (not label or not url or not isinstance(key_id, (int, str))
                or isinstance(key_id, bool) or not _acceptable(label, title, types, kind, employment_type)):
            continue
        row = _row(name, f"{code}:{key_id}", label, _clean(item.get("company"), 200),
                         _clean(item.get("location")), [selected], types, _plain(item.get("snippet")),
                         url, None, _stamp(item.get("updated")), None, stamp, "freelance" if role == "contract" else "employment",
                         f"Jooble's {selected} regional market; verify location and work authorization. Source supplies a snippet and last-update date, not guaranteed publication date.")
        # Jooble gives the update date, not the publish date
        if row["published_at"]:
            row["date_kind"] = "updated"
        rows.append(row)
    total = _total(data.get("totalCount"))
    return rows, _status(name, doc, "ok", fetched_at=stamp, fetched_count=min(len(entries), PAGE_SIZE),
                         eligible_count=len(rows), truncated=total is None or total > min(len(entries), PAGE_SIZE) or len(entries)>PAGE_SIZE,
                         provider_total_count=total,
                         message="One bounded page from the configured regional Jooble API. Source totals precede local eligibility and deduplication.")


# Convert one USAJOBS result to our format
def _usajobs_row(item, title, country, employment_type, remote, stamp):
    # Skip an invalid item
    if not isinstance(item, dict):
        return None
    d = item.get("MatchedObjectDescriptor")
    # Skip an item without job details
    if not isinstance(d, dict):
        return None
    label = _clean(d.get("PositionTitle"), 200)
    key_id = item.get("MatchedObjectId")
    official_hosts = {"usajobs.gov", "www.usajobs.gov"}
    url = _url(d.get("PositionURI"), official_hosts, ("/job/", "/GetJob/ViewDetails/"))
    # Skip a job without title, link or id
    if not label or not url or not isinstance(key_id, (str, int)) or isinstance(key_id, bool):
        return None
    # Keep only the dictionary items of a list
    def dict_entries(value):
        return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []
    countries = list(dict.fromkeys(c for loc in dict_entries(d.get("PositionLocation"))
                    if (raw := _clean(loc.get("CountryCode"))) and
                    (c := canonical_country(COUNTRY_ALIASES.get(raw.upper(), raw)))))
    # Skip a job from another country
    if country and country not in countries:
        return None
    schedules = [_type(x.get("Name")) for x in dict_entries(d.get("PositionSchedule"))]
    offers = [_type(x.get("Name")) for x in dict_entries(d.get("PositionOfferingType"))]
    types = list(dict.fromkeys(t for t in [*schedules, *offers] if t))
    # Skip a job that does not match the search
    if not _acceptable(label, title, types, "employment", employment_type):
        return None
    expires = _stamp(d.get("ApplicationCloseDate"))
    # Skip an expired job
    if expires and datetime.fromisoformat(expires) <= _now():
        return None
    details = d.get("UserArea") or {}
    details = details.get("Details") if isinstance(details, dict) else {}
    details = details if isinstance(details, dict) else {}
    role_remote = next((x for x in (d.get("RemoteIndicator"), details.get("RemoteIndicator")) if isinstance(x, bool)), None)
    # Use the remote filter that was sent to the provider
    if remote is not None and role_remote is None:
        role_remote = remote  # documented exact RemoteIndicator filter was sent to provider
    # Skip a job with a different remote status
    if remote is not None and role_remote is not remote:
        return None
    who = details.get("WhoMayApply")
    who = _clean(who.get("Name")) if isinstance(who, dict) else ""
    desc = " ".join(x for x in (_plain(details.get("JobSummary")), _plain(d.get("QualificationSummary")),
                                _plain(details.get("MajorDuties"))) if x)[:16000]
    # Use the other description fields if the main one is empty
    if not desc:
        desc = " ".join(_plain(x.get("Content")) for x in dict_entries(d.get("PositionFormattedDescription")))[:16000]
    pay = next(iter(dict_entries(d.get("PositionRemuneration"))), {})
    minimum, maximum = _number(pay.get("MinimumRange")), _number(pay.get("MaximumRange"))
    salary_period = {"pa":"year", "ph":"hour"}.get(_clean(pay.get("RateIntervalCode")).casefold())
    apply_uris = d.get("ApplyURI")
    apply = next((v for u in apply_uris if (v := _url(u, official_hosts, ("/job/", "/GetJob/ViewDetails/")))), None) if isinstance(apply_uris, list) else None
    note = ("Unofficial display of USAJOBS public federal listings, not endorsed by OPM. "
            "Public announcements target U.S. citizen applicants; verify the official hiring path, citizenship and work-authorization requirements.")
    # Add who is allowed to apply
    if who:
        note += " Provider eligibility: " + who + "."
    return _row("USAJOBS", key_id, label, _clean(d.get("OrganizationName"), 200),
                _clean(d.get("PositionLocationDisplay")), countries, types, desc, url, apply,
                _stamp(d.get("PublicationStartDate")), expires, stamp, "employment", note, role_remote,
                minimum, maximum, "USD" if minimum is not None or maximum is not None else None, salary_period)


# Get US government jobs from the USAJOBS API
def fetch_usajobs(title="", country="", kind="employment", employment_type=None, experience_level=None, remote=None):
    name, doc = "USAJOBS", USAJOBS_DOC
    selected = canonical_country(country) if country else ""
    # Skip USAJOBS for searches it does not support
    if kind != "employment" or selected not in ("", "United States") or experience_level or employment_type not in (None, "", "full_time", "part_time"):
        return _not_configured(name, doc, "USAJOBS adapter covers public U.S. federal employment; unsupported market, seniority or schedule filter.")
    key = os.environ.get("CAREERPILOT_USAJOBS_KEY")
    email = os.environ.get("CAREERPILOT_USAJOBS_EMAIL")
    # Skip if the API key or email is not set
    if not key or not email:
        return _not_configured(name, doc, "USAJOBS API key and registered email are not configured.")
    params = {"ResultsPerPage": PAGE_SIZE, "Page": 1, "WhoMayApply": "Public", "Fields": "Full",
              "SortField": "opendate", "SortDirection": "Desc"}
    # Add the job title to the search
    if title.strip():
        params["PositionTitle"] = title
    # Add the full-time or part-time filter
    if employment_type:
        params["PositionScheduleTypeCode"] = "1" if employment_type == "full_time" else "2"
    # Add the remote filter
    if remote is not None:
        params["RemoteIndicator"] = "True" if remote else "False"
    try:
        data = _send(USAJOBS_ENDPOINT, params=params,
                     headers={"Host": "data.usajobs.gov", "User-Agent": email, "Authorization-Key": key})
        result = data.get("SearchResult")
        entries = result.get("SearchResultItems") if isinstance(result, dict) else None
        # The answer must contain a list of jobs
        if not isinstance(entries, list):
            raise _SafeError("Unexpected USAJOBS response.")
    except Exception as exc:
        return _failure(name, doc, exc)
    stamp = _now().isoformat()
    rows = [row for item in entries[:PAGE_SIZE] if (row := _usajobs_row(item, title, selected, employment_type, remote, stamp))]
    total = _total(result.get("SearchResultCountAll"))
    return rows, _status(name, doc, "ok", fetched_at=stamp, fetched_count=min(len(entries), PAGE_SIZE),
                         eligible_count=len(rows), truncated=total is None or total > min(len(entries), PAGE_SIZE) or len(entries)>PAGE_SIZE,
                         provider_total_count=total,
                         message="One bounded page of public U.S. federal announcements. Not affiliated with OPM; verify citizenship and other eligibility requirements.")

