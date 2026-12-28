"""Resume parsing: file -> text -> structured JSON.

Rule based on purpose (regular expressions + section detection + the skill dictionary),
so every field can be traced back to the text. Nothing is guessed: a field that cannot
be found is returned as null or an empty list.
"""
import re
import unicodedata
from datetime import date
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from app.config import settings
from app.services.skill_extractor import extract_skills
from app.utils.exceptions import AppError

EXTENSIONS = (".pdf", ".docx", ".txt")
SECTIONS = {
    "summary": r"(professional |career |executive )?(summary|profile|objective)|about( me)?",
    "education": r"education(al background)?|academic (background|qualifications?)|qualifications?",
    "experience": r"((work|professional|relevant|industry) )?experience|employment( history)?|work history|internships?",
    "skills": r"((technical|core|key|soft|professional) )?skills( (and|&) (tools|technologies))?|technologies|tech stack|competenc(ies|es)|tools",
    "projects": r"((academic|personal|key|selected|university) )?projects",
    "certifications": r"certifications?|licen[sc]es?( (and|&) certifications?)?|courses|training",
    "languages": r"languages",
    "achievements": r"achievements|awards|honou?rs( (and|&) awards)?",
    "other": r"interests|hobbies|references|activities|extracurricular( activities)?|volunteer(ing)?( experience)?|publications",
}
HEADING = re.compile(r"^\W*(?P<name>" + "|".join(f"(?P<{k}>{v})" for k, v in SECTIONS.items())
                     + r")\s*(?::\s*(?P<rest>.*))?\W*$", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w/])\+?\(?\d[\d\s().-]{7,16}\d(?!\w)")
URL = re.compile(r"(?:https?://|www\.)[^\s,;|<>()]+|(?:linkedin\.com|github\.com)/[^\s,;|<>()]+", re.I)
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
POINT = rf"(?:{MONTH}\s+)?(?:19|20)\d{{2}}"
DATE_RANGE = re.compile(rf"(?P<start>{POINT})\s*(?:-|–|—|to|until)\s*(?P<end>{POINT}|present|current|now|ongoing)", re.I)
YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
BULLET = re.compile(r"^\s*(?:[-•*▪●◦‣·○■]|\d+[.)])\s+")
DEGREE = re.compile(
    r"\b(?:ph\.?d|doctorate|m\.?phil|mba|m\.?tech|m\.?sc?|msc|master(?:'?s)?|b\.?tech|bba|bscs|bsai|bsse|bcs|b\.?eng?|"
    r"b\.?sc?|b\.?a|bachelor(?:'?s)?|associate(?:'?s)? degree|diploma|intermediate|matriculation|"
    r"a[- ]levels?|o[- ]levels?|f\.?sc|hssc|ssc|high school)\b(?!\.\w)", re.I)
INSTITUTION = re.compile(r"\b(university|institute|college|school|academy|polytechnic)\b", re.I)
TITLE_WORD = re.compile(
    r"\b(engineer|developer|analyst|intern|manager|scientist|designer|consultant|assistant|lead|officer|"
    r"specialist|associate|administrator|architect|teacher|tutor|researcher|programmer|executive|"
    r"coordinator|freelancer|trainee|instructor|director|technician|representative)\b", re.I)
HUMAN_LANGUAGES = {"english", "urdu", "hindi", "arabic", "french", "german", "spanish", "chinese", "mandarin",
                   "punjabi", "sindhi", "pashto", "balochi", "persian", "turkish", "russian", "japanese",
                   "korean", "italian", "portuguese", "bengali", "dutch", "malay", "indonesian", "tamil"}
SEPARATORS = re.compile(r"\s+[|–—-]\s+|\s*[|•·]\s*|,\s+|\s+@\s+|\s+at\s+", re.I)
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


# ---------------------------------------------------------------- file -> text
def extract_text(filename, data):
    """Read PDF / DOCX / TXT bytes. Raises AppError with a specific code for every bad input."""
    # Reject files over 5 MB
    if len(data) > settings.max_upload_bytes:
        raise AppError("File is larger than 5 MB.", "FILE_TOO_LARGE", 413)
    # Reject empty files
    if not data:
        raise AppError("The file is empty.", "EMPTY_FILE")
    ext = Path(filename or "").suffix.lower()
    # Accept only PDF, DOCX and TXT
    if ext not in EXTENSIONS:
        raise AppError("Unsupported file type. Upload a PDF, DOCX or TXT file.", "INVALID_FILE")
    # The content must match the extension (a renamed .exe is rejected).
    if (ext == ".pdf" and not data.lstrip()[:5].startswith(b"%PDF")) or (ext == ".docx" and data[:2] != b"PK"):
        raise AppError(f"This is not a valid {ext[1:].upper()} file.", "CORRUPTED_FILE")
    try:
        # Read a PDF file
        if ext == ".pdf":
            reader = PdfReader(BytesIO(data))
            # Password-protected PDFs cannot be read
            if reader.is_encrypted:
                raise AppError("The PDF is password protected. Remove the password or paste the text.",
                               "PASSWORD_PROTECTED")
            body = "\n".join(page.extract_text() or "" for page in reader.pages)
        # Read a Word file
        elif ext == ".docx":
            document = Document(BytesIO(data))
            parts = [p.text for p in document.paragraphs]
            for table in document.tables:           # resumes are often laid out in tables
                for row in table.rows:
                    parts.extend(dict.fromkeys(cell.text for cell in row.cells))   # merged cells repeat
            body = "\n".join(parts)
        else:
            body = _decode(data)
    except AppError:
        raise
    except Exception as error:
        raise AppError("The file is corrupted or cannot be read. Try another file or paste the text.",
                       "CORRUPTED_FILE") from error
    body = clean_text(body)
    # No text was found, probably a scanned file
    if not body:
        hint = " It looks like a scanned (image-only) PDF: run OCR first or paste the text." if ext == ".pdf" else ""
        raise AppError("No readable text found in the file." + hint, "NO_TEXT")
    return body


# Convert the bytes of a text file to text
def _decode(data):
    # The file uses UTF-16 encoding
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):          # UTF-16 byte order mark (Notepad "Unicode")
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeError:
        return data.decode("cp1252", errors="replace")


def clean_text(text):
    """Normalise unicode (ligatures, odd spaces), line endings and repeated blank lines."""
    text = unicodedata.normalize("NFKC", text).replace("\x00", "")
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", "\n".join(line.strip() for line in text.split("\n"))).strip()


# ---------------------------------------------------------------- text -> sections
def split_sections(text):
    """Return (header_lines, {section: [lines]}). A heading is a short line such as 'Education' or 'Skills:'."""
    header, sections, current = [], {}, None
    for line in text.split("\n"):
        match = HEADING.match(line) if len(line) <= 60 or ":" in line[:40] else None
        # This line is a section heading
        if match and (match.group("rest") is None or len(line.split(":")[0]) <= 40):
            current = next(k for k in SECTIONS if match.group(k))
            sections.setdefault(current, [])
            # Keep any text written after the heading
            if match.group("rest"):
                sections[current].append(match.group("rest").strip())
        # Lines before the first heading belong to the header
        elif current is None:
            header.append(line)
        else:
            sections[current].append(line)
    return header, sections


def _blocks(lines):
    """Group section lines into entries. A new entry starts after a blank line, or at a
    non-bullet line that follows bullet lines."""
    blocks, current, seen_bullet = [], [], False
    for line in lines:
        is_bullet = bool(BULLET.match(line))
        # A new entry starts here
        if not line.strip() or (current and seen_bullet and not is_bullet):
            # Save the previous entry
            if current:
                blocks.append(current)
            current, seen_bullet = [], False
            # Skip the empty line
            if not line.strip():
                continue
        current.append(line)
        seen_bullet = seen_bullet or is_bullet
    # Save the last entry
    if current:
        blocks.append(current)
    return blocks


def _month_index(point):
    """'Jan 2023' -> months since year 0 (for durations)."""
    year = int(YEAR.search(point).group())
    month = MONTHS.get(point.strip()[:3].lower(), 1)
    return year * 12 + month


# Find the start date, end date and duration
def _dates(text):
    match = DATE_RANGE.search(text)
    # No date range, so use a single year if there is one
    if not match:
        years = YEAR.findall(text)
        return (None, YEAR.search(text).group() if years else None, None)
    start, end = match.group("start"), match.group("end")
    current = not YEAR.search(end)
    end_index = date.today().year * 12 + date.today().month if current else _month_index(end)
    months = max(0, end_index - _month_index(start)) + (0 if YEAR.fullmatch(start.strip()) else 1)
    return start, ("Present" if current else end), months


# Remove the bullet symbol from a line
def _strip_bullet(line):
    return BULLET.sub("", line).strip()


def _items(lines):
    """Flat list from a section written as bullets, lines or comma separated values."""
    out = []
    for line in lines:
        out.extend(p.strip(" .") for p in re.split(r"[,;|•·]", _strip_bullet(line)) if p.strip(" ."))
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------- field extraction
def _name(header):
    for line in header[:5]:
        line = re.sub(r"\s+", " ", SEPARATORS.split(line)[0]).strip()
        words = line.split()
        # This line looks like a person's name
        if (2 <= len(words) <= 4 and all(re.fullmatch(r"[^\W\d_][^\W\d_.'-]*\.?", w) for w in words)
                and all(w[0].isupper() for w in words) and not HEADING.match(line) and not TITLE_WORD.search(line)
                and not re.search(r"\b(curriculum|vitae|resume|cv)\b", line, re.I)):
            return line.title() if line.isupper() else line
    return None


# Find the location in the header
def _location(header):
    for line in header[:8]:
        for part in re.split(r"\s*[|•·]\s*|\s{2,}", EMAIL.sub("", URL.sub("", PHONE.sub("", line)))):
            match = re.fullmatch(r"(?:address:\s*|location:\s*)?([A-Z][\w .'-]+,\s*[A-Z][\w .'-]+(?:,\s*[A-Z][\w .'-]+)?)",
                                 part.strip(" ,"), re.I)
            # This part looks like "City, Country"
            if match and not re.search(r"\d{3,}", part) and not DEGREE.search(part) and len(part) < 60:
                return match.group(1).strip()
    return None


# Find the LinkedIn, GitHub and portfolio links
def _links(text):
    links = {"linkedin": None, "github": None, "portfolio": None}
    for url in URL.findall(text):
        url = url.rstrip(".")
        kind = "linkedin" if "linkedin.com" in url.lower() else "github" if "github.com" in url.lower() else "portfolio"
        links[kind] = links[kind] or url
    return links


# Find the phone number
def _phone(text):
    for line in text.splitlines():
        line = URL.sub(" ", EMAIL.sub(" ", line))
        for match in PHONE.finditer(line):
            digits = re.sub(r"\D", "", match.group())
            # Avoid treating dataset sizes, revenues and other achievement metrics as phone numbers.
            suffix = line[match.end():].lstrip()
            prefix = line[:match.start()].rstrip()
            # Skip numbers that are amounts or measurements
            if re.match(r"[A-Za-z%]", suffix) or prefix.endswith(("$", "£", "€")):
                continue
            # A valid phone number has 9 to 15 digits
            if 9 <= len(digits) <= 15 and not DATE_RANGE.search(match.group()):
                return match.group().strip()
    return None


# Get the education entries
def _education(lines):
    groups = []                      # one group per degree line (plus the lines that follow it)
    for line in (l for l in lines if l.strip()):
        # Start a new entry at each degree
        if DEGREE.search(line) or not groups:
            groups.append([])
        groups[-1].append(_strip_bullet(line))
    entries = []
    for group in groups:
        text = " | ".join(group)
        parts = [p.strip() for p in re.split(r"\s+[|–—]\s+|\s+-\s+|,\s+|\s*\|\s*", text) if p.strip()]
        degree = next((p for p in parts if DEGREE.search(p)), None)
        institution = next((p for p in parts if INSTITUTION.search(p) and p != degree), None)
        # Split "degree at university" into two parts
        if degree and institution is None and INSTITUTION.search(degree):   # "BS AI at FAST University"
            pieces = re.split(r"\s+(?:at|from)\s+", degree, maxsplit=1, flags=re.I)
            degree, institution = pieces if len(pieces) == 2 else (degree, None)
        start, end, _ = _dates(text)
        # Save the entry if a degree or institution was found
        if degree or institution:
            entries.append({"degree": degree, "institution": institution, "start_date": start,
                            "graduation_date": end, "details": text})
    return entries


# Get the work experience entries
def _experience(lines):
    entries = []
    for block in _blocks(lines):
        head = [l for l in block if not BULLET.match(l)]
        bullets = [_strip_bullet(l) for l in block if BULLET.match(l)]
        # An inline role/company/date heading is complete on its first line.
        # For a multiline heading, consider only short label/date lines, not descriptions.
        header, details = head[:1], head[1:]
        # The heading may continue on the next lines
        if header and len(SEPARATORS.split(header[0])) == 1 and not YEAR.search(header[0]):
            while details and len(header) < 3:
                line = details[0]
                # This line is a description, not a heading
                if (len(line.split()) > 8 or line.endswith((".", "!", "?"))
                        or re.match(r"^(built|created|developed|designed|implemented|managed|led|tested|"
                                    r"analy[sz]ed|improved|automated|worked|responsible|delivered|"
                                    r"collaborated|integrated|deployed|wrote|supported|used)\b", line, re.I)):
                    break
                header.append(details.pop(0))
        head_text = " | ".join(header)
        start, end, months = _dates(head_text)
        parts = [p.strip(" ()") for p in SEPARATORS.split(DATE_RANGE.sub("", head_text)) if p.strip(" ()")]
        parts = [p for p in parts if not YEAR.fullmatch(p)]
        title = next((p for p in parts if TITLE_WORD.search(p)), None)
        company = next((p for p in parts if p != title and not TITLE_WORD.search(p)), None) if title else None
        # Skip an entry without useful information
        if not (title or start or end or bullets or details):
            continue
        entries.append({"title": title, "company": company, "start_date": start, "end_date": end,
                        "duration_months": months, "highlights": [*details, *bullets]})
    return entries


# Get the project entries
def _projects(lines):
    entries = []
    for block in _blocks(lines):
        head = _strip_bullet(block[0])
        name, _, inline = head.partition(":") if ":" in head[:60] else (head, "", "")
        # Split "name - description" into two parts
        if not inline and re.search(r"\s[–—-]\s", head):
            name, inline = re.split(r"\s[–—-]\s", head, maxsplit=1)
        details = [inline.strip()] if inline.strip() else []
        details += [_strip_bullet(l) for l in block[1:]]
        # Save the project if it has a name
        if name.strip():
            entries.append({"name": DATE_RANGE.sub("", name).strip(" ()|,"),
                            "description": " ".join(details) or None, "highlights": details})
    return entries


@lru_cache(maxsize=1)
def _nlp():
    """Optional spaCy NER (only if spaCy and en_core_web_sm are installed)."""
    try:
        import spacy
        return spacy.load("en_core_web_sm", disable=["parser", "lemmatizer"])
    except Exception:
        return None


def parse_resume(text):
    """Structured resume. Every value comes from the text; missing values are null / []."""
    text = clean_text(text)
    header, sections = split_sections(text)
    header_text = "\n".join(header)
    name, location = _name(header), _location(header)
    # Use spaCy if the name or location was not found
    if (name is None or location is None) and _nlp():          # NER fallback, header only
        doc = _nlp()(header_text[:600])
        name = name or next((e.text for e in doc.ents if e.label_ == "PERSON"), None)
        location = location or next((e.text for e in doc.ents if e.label_ == "GPE"), None)
    email = EMAIL.search(text)
    skills = extract_skills(text)
    experience = _experience(sections.get("experience", []))
    months = [e["duration_months"] for e in experience if e["duration_months"]]
    summary = " ".join(l for l in sections.get("summary", []) if l.strip()) or None
    return {
        "name": name,
        "email": email.group() if email else None,
        "phone": _phone("\n".join(header[:8])) or _phone("\n".join(
            line for line in text.splitlines() if re.search(r"\b(?:phone|mobile|tel(?:ephone)?|whatsapp)\s*:", line, re.I))),
        "location": location,
        "links": _links(text),
        "summary": summary,
        "education": _education(sections.get("education", [])),
        "experience": experience,
        "total_experience_months": sum(months) if months else None,
        "projects": _projects(sections.get("projects", [])),
        "certifications": _items(sections.get("certifications", [])),
        "languages": [i for i in _items(sections.get("languages", []))
                      if i.split()[0].strip("():-").lower() in HUMAN_LANGUAGES],
        "technical_skills": [s["name"] for s in skills["skills"] if s["type"] == "technical"],
        "soft_skills": [s["name"] for s in skills["skills"] if s["type"] == "soft"],
        "skill_details": skills["skills"],
        "negated_skills": skills["negated"],
        "sections_found": [k for k in sections if k != "other"],
    }


# ---------------------------------------------------------------- structured JSON -> text
def structured_to_text(data):
    """Render a structured resume (from the CV builder) as plain text with standard headings."""
    # Join the filled values with a "|"
    def join(*values):
        return " | ".join(str(v) for v in values if v)

    lines = [data.get("name") or "", join(data.get("email"), data.get("phone"), data.get("location"))]
    links = data.get("links") or {}
    lines.append(join(links.get("linkedin"), links.get("github"), links.get("portfolio")))

    # Add a section with its heading
    def section(title, rows):
        rows = [r for r in rows if r]
        # Skip empty sections
        if rows:
            lines.extend(["", title, *rows])

    section("Summary", [data.get("summary")])
    section("Education", [join(e.get("degree"), e.get("institution"),
                               join(e.get("start_date"), e.get("graduation_date")).replace(" | ", " - "))
                          for e in data.get("education") or []])
    for title, key, head in (("Experience", "experience", ("title", "company")), ("Projects", "projects", ("name",))):
        rows = []
        for entry in data.get(key) or []:
            dates = join(entry.get("start_date"), entry.get("end_date")).replace(" | ", " - ")
            rows.append(join(*(entry.get(h) for h in head), dates))
            details = entry.get("highlights") or ([entry["description"]] if entry.get("description") else [])
            rows.extend(f"- {d}" for d in details)
            rows.append("")
        section(title, rows[:-1] if rows else rows)
    skills = [*(data.get("technical_skills") or data.get("skills") or []), *(data.get("soft_skills") or [])]
    section("Skills", [", ".join(skills)])
    section("Certifications", [f"- {c}" for c in data.get("certifications") or []])
    section("Languages", [", ".join(data.get("languages") or [])])
    return clean_text("\n".join(lines))
