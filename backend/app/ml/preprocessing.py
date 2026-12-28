"""Text preprocessing shared by the dataset pipeline and the matching engine."""
import html
import re

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

from app.services.skill_extractor import get_extractor

# Words that appear in almost every job posting and say nothing about the role.
POSTING_STOPWORDS = {
    "job", "role", "position", "candidate", "candidates", "company", "work", "working", "team",
    "including", "ability", "responsibilities", "requirements", "required", "preferred",
    "qualifications", "skills", "strong", "years", "year", "experience", "etc", "new", "must",
    "equal", "opportunity", "employer", "benefits", "apply", "looking", "join", "help",
}
STOPWORDS = frozenset(ENGLISH_STOP_WORDS) | POSTING_STOPWORDS


def clean_html(text):
    """Strip HTML tags and entities, normalise whitespace."""
    text = re.sub(r"<[^>]+>", " ", str(text)).replace("\ufffd", " ")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


# Clean extra spaces and line endings
def normalize_whitespace(text):
    return re.sub(r"[ \t]+", " ", re.sub(r"\r\n?", "\n", text)).strip()


def tokenize(text):
    """Analyzer used by TfidfVectorizer.

    lowercase -> tokenize (keeps c++, c#, .net, node.js) -> collapse skill phrases to one
    token ("machine learning"/"ML" -> machine_learning) -> drop stopwords and pure numbers.
    Emails, links and phone numbers are removed first (no personal identifiers in matching).
    """
    return [t for t in get_extractor().matching_tokens(text)
            if t not in STOPWORDS and not t.replace(".", "").isdigit() and (len(t) > 1 or t in ("c", "r"))]
