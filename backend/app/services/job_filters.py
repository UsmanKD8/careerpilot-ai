"""Conservative posting-location matching for the offline job catalog.

Country describes the posted location, not citizenship, visa eligibility, or
remote hiring approval. Locations that cannot be resolved remain unknown.
No internet/geocoding service or external personal information is used.
"""
from collections import Counter
import re

import numpy as np

from app.utils.dataset import categorize

# The processed source expresses many USA locations as City, ST.
_US_STATES = frozenset("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split())
_COUNTRY_NAMES = """United States|United Kingdom|Pakistan|India|Canada|Germany|Kenya|United Arab Emirates|Saudi Arabia|Qatar|Oman|Bahrain|Kuwait|Australia|New Zealand|Ireland|France|Netherlands|Spain|Italy|Portugal|Belgium|Switzerland|Austria|Sweden|Norway|Denmark|Finland|Iceland|Poland|Czechia|Greece|Turkey|Ukraine|Romania|Bulgaria|Hungary|Slovakia|Croatia|Slovenia|Serbia|Estonia|Latvia|Lithuania|Russia|Georgia|Armenia|Azerbaijan|Israel|Jordan|Lebanon|Egypt|Morocco|Tunisia|Algeria|South Africa|Nigeria|Ghana|Ethiopia|Tanzania|Uganda|China|Japan|South Korea|Taiwan|Singapore|Malaysia|Indonesia|Philippines|Thailand|Vietnam|Bangladesh|Sri Lanka|Nepal|Afghanistan|Mexico|Brazil|Argentina|Chile|Colombia|Peru|Costa Rica|Panama|Ecuador|Uruguay|Paraguay|Bolivia"""
_ALIASES = {name.casefold(): name for name in _COUNTRY_NAMES.split("|")}
_ALIASES.update({
    "usa": "United States", "us": "United States", "u.s.": "United States",
    "u.s.a.": "United States", "united states of america": "United States",
    "uk": "United Kingdom", "u.k.": "United Kingdom", "great britain": "United Kingdom",
    "england": "United Kingdom", "scotland": "United Kingdom", "wales": "United Kingdom",
    "northern ireland": "United Kingdom", "uae": "United Arab Emirates",
    "czech republic": "Czechia", "türkiye": "Turkey",
})
# Explicit known US metro labels present in the catalog; ambiguous unqualified
# city/region strings (e.g. "Greater Richmond Region", "NAMER") remain unknown.
_US_METROS = frozenset(name.casefold() for name in (
    "New York City Metropolitan Area", "New York Metropolitan Area",
    "San Francisco Bay Area", "Washington DC-Baltimore Area",
    "Texas Metropolitan Area", "Los Angeles Metropolitan Area",
    "Dallas-Fort Worth Metroplex", "Raleigh-Durham-Chapel Hill Area",
    "Greater Chicago Area", "Greater Seattle Area", "San Diego Metropolitan Area",
    "Ohio Metropolitan Area", "Oregon Metropolitan Area", "Denver Metropolitan Area",
    "Greater Minneapolis-St. Paul Area", "Nashville Metropolitan Area",
    "Greater Houston", "Greater Boston", "Greater Philadelphia",
    "Miami-Fort Lauderdale Area", "Buffalo-Niagara Falls Area",
    "Salt Lake City Metropolitan Area", "Greater Indianapolis",
    "Detroit Metropolitan Area", "South Carolina Metropolitan Area",
    "Greater Phoenix Area", "Omaha Metropolitan Area",
    "Greensboro--Winston-Salem--High Point Area", "Greater Pittsburgh Region",
    "Albuquerque-Santa Fe Metropolitan Area", "Des Moines Metropolitan Area",
    "Greater Tampa Bay Area", "Huntsville-Decatur-Albertville Area",
    "Blacksburg-Christiansburg-Radford Area", "Greater Sacramento",
    "Nebraska Metropolitan Area", "Baton Rouge Metropolitan Area",
    "Utica-Rome Area", "Greater Sioux Falls Area", "Memphis Metropolitan Area",
    "Tallahassee Metropolitan Area", "Greater Reno Area", "Greater Harrisburg Area",
    "Greater New Orleans Region", "Las Vegas Metropolitan Area",
    "Indiana Metropolitan Area", "Boise Metropolitan Area", "Spokane-Coeur d'Alene Area",
    "Wisconsin Metropolitan Area", "Greater Milwaukee", "Little Rock Metropolitan Area",
    "Lubbock-Levelland Area", "Greater Fort Collins Area", "Maine Metropolitan Area",
    "Austin, Texas Metropolitan Area",
))


# Lowercase a value and trim its spaces
def normalized(value):
    return str(value or "").strip().casefold()


def canonical_country(value):
    """Canonical known label or stripped user-entered country."""
    return _ALIASES.get(normalized(value), str(value or "").strip())


def posting_country(location):
    """Resolve only explicit countries or identifiable US state/metro notation."""
    place = str(location or "").strip()
    parts = [part.strip() for part in place.split(",") if part.strip()]
    # No location was given
    if not parts:
        return None
    # Known US city areas
    if normalized(place) in _US_METROS:
        return "United States"
    # The last part is a known country name
    if normalized(parts[-1]) in _ALIASES:
        return _ALIASES[normalized(parts[-1])]
    # The last part is a US state code
    if len(parts) > 1 and parts[-1] in _US_STATES:
        return "United States"
    # Countries not in our alias map are left unknown, not guessed from city names.
    return None


# Split a job title into words
def title_terms(value):
    return re.findall(r"\w+(?:[+#]+|(?:\.\w+)*)", normalized(value))


# Check whether a job title matches the searched title
def title_matches(title, value):
    terms = title_terms(value)
    haystack = set(title_terms(title))
    return bool(terms) and all(t in haystack for t in terms)


def matches_job(job, filters):
    """Apply AND filters; unknown values never silently pass a selected constraint."""
    # No filters means every job matches
    if not filters:
        return True
    for field in ("category", "experience_level", "employment_type"):
        # Reject the job if this field is different
        if normalized(filters.get(field)) and normalized(job.get(field)) != normalized(filters[field]):
            return False
    # Check the country filter
    if normalized(filters.get("country")):
        country = job.get("country")
        # Reject the job if the country is unknown or different
        if not country or normalized(canonical_country(country)) != normalized(canonical_country(filters["country"])):
            return False
    # Reject the job if the location is different
    if normalized(filters.get("location")) and normalized(filters["location"]) not in normalized(job.get("location")):
        return False
    # Reject the job if the title does not match
    if normalized(filters.get("title")) and not title_matches(job.get("title"), filters["title"]):
        return False
    # Check the remote filter
    if filters.get("remote") is not None:
        actual = job.get("remote")
        # Reject the job if remote is unknown or different
        if actual is None or bool(actual) != filters["remote"]:
            return False
    return True


# Mark which dataset jobs pass the filters
def dataset_mask(index, filters):
    # No filters, so allow every job
    if not filters:
        return np.ones(len(index.frame), dtype=bool)
    return np.array([matches_job(row, filters) for row in index.filter_rows], dtype=bool)


# Prepare the job fields used for filtering
def filter_rows(frame):
    columns = ["title", "location", "category", "experience_level", "employment_type", "remote"]
    rows = frame[columns].to_dict(orient="records")
    for row in rows:
        row["country"] = posting_country(row["location"])
    return rows


# Collect the details of a custom or live job
def custom_metadata(role):
    return {
        "country": canonical_country(role.country) if role.country else posting_country(role.location),
        "remote": role.remote if role.remote is not None else (True if normalized(role.location) == "remote" else None),
        "category": role.category or categorize(role.title),
        "experience_level": role.experience_level,
        "employment_type": role.employment_type,
        "source": role.source or "custom",
        "source_url": role.source_url,
        "application_url": role.application_url,
        "published_at": role.published_at,
        "date_kind": role.date_kind,
        "expires_at": role.expires_at,
        "fetched_at": role.fetched_at,
        "kind": role.kind,
        "salary_min": role.salary_min,
        "salary_max": role.salary_max,
        "currency": role.currency,
        "salary_period": role.salary_period,
        "salary_text": role.salary_text,
        "eligible_locations": role.eligible_locations or [],
        "eligibility_note": role.eligibility_note,
        "timezone_restrictions": role.timezone_restrictions or [],
    }


# Count the options shown in the filter menus
def facets(index):
    # Count how often each value of a field appears
    def counts(field):
        counter = Counter(row[field] for row in index.filter_rows if row[field] is not None)
        return [{"value": value, "count": count} for value, count in sorted(counter.items(), key=lambda item: (-item[1], item[0]))]
    remote_counts = Counter(row["remote"] for row in index.filter_rows)
    return {
        "total_jobs": len(index.frame),
        "countries": counts("country"),
        "categories": counts("category"),
        "experience_levels": counts("experience_level"),
        "employment_types": counts("employment_type"),
        "unknown_country": sum(row["country"] is None for row in index.filter_rows),
        "unknown_experience_level": sum(row["experience_level"] is None for row in index.filter_rows),
        "unknown_employment_type": sum(row["employment_type"] is None for row in index.filter_rows),
        "remote": {"remote": remote_counts[True], "non_remote": remote_counts[False], "unknown": remote_counts[None]},
        "country_note": "Country uses explicit country names and recognized US state/metro notation. Unresolved locations stay unknown.",
        "remote_note": "Remote is the original posting flag; unknown is not onsite, and remote does not establish worldwide eligibility.",
    }
