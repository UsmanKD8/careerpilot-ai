"""Skill extraction with a categorized dictionary, aliases and simple rules.

How it works (explain this in the viva):
1. The text is split into tokens. Technical punctuation is kept, so "C++", "C#",
   ".NET" and "Node.js" stay as single tokens.
2. We slide over the tokens and look up the longest phrase (up to max_n tokens)
   in a dictionary of skill names and aliases. Longest-first means
   "React Native" wins over "React" and "PL/SQL" wins over "SQL".
3. Because we match whole tokens, "Java" never matches inside "JavaScript" and
   "SQL" never matches inside "MySQL" (word-boundary matching).
4. A skill that appears after a negation word in the same clause
   ("no experience with Docker") is reported as negated, not as a skill.
"""
import json
import re
from functools import lru_cache

from app.config import settings

TOKEN = re.compile(r"\.?\w+(?:\.\w+)*(?:\+\+|#)?")
GAP = re.compile(r"[\s\-/&.]*")                       # allowed between words of one phrase
CLAUSE_BREAK = re.compile(r"[.;!?\n]")
IDENTIFIERS = re.compile(r"\S+@\S+|https?://\S+|www\.\S+|\b[\w-]+\.(?:com|org|io|dev|me)/\S*|\+?\d[\d\s().-]{7,}\d")
SOFT_CATEGORIES = {"Communication", "Leadership"}
# Short or ambiguous forms that only count with this exact capitalisation.
CASE_SENSITIVE = {"C", "R", "Go", "AI", "BI", "DL", "TS", "REST", "SEM", "SAS", "Swift", "Sketch",
                  "Hive", "Rails", "Dart", "Helm", "RAG", "GAN", "NER", "ASR", "EDA", "CRO", "ELT",
                  "DBA", "JAX", "Spark", "Oracle", "Ionic"}
NEGATIONS = {"no", "not", "never", "without", "lack", "lacks", "lacking", "unfamiliar", "cannot"}
CONTRAST = {"but", "however", "although", "though", "except", "yet"}
SINGLE_NEXT = {"programming", "language", "developer", "studio", "shiny"}
SINGLE_PREV = {"in", "and", "using", "with", "language", "languages"}


def strip_identifiers(text):
    """Remove emails, links and phone numbers so they never influence matching."""
    return IDENTIFIERS.sub(" ", text)


def _key(tokens):
    return " ".join(t.lower() for t in tokens)


class SkillExtractor:
    def __init__(self, knowledge_base):
        self.category = {}   # canonical name -> category
        self.forms = {}      # "power bi" -> ("Power BI", exact surface or None)
        self.first = set()   # first tokens of all forms (fast skip)
        self.dotted = set()  # tokens like "node.js" that must not be split on "."
        self.max_n = 1
        for category, skills in knowledge_base.items():
            for name, aliases in skills.items():
                self.category[name] = category
                for form in [name, *aliases]:
                    self._add(form, name)

    def _add(self, form, name):
        tokens = TOKEN.findall(form)
        if not tokens:
            return
        self.forms.setdefault(_key(tokens), (name, form if form in CASE_SENSITIVE else None))
        self.first.add(tokens[0].lower())
        self.dotted.update(t.lower() for t in tokens if "." in t)
        self.max_n = max(self.max_n, len(tokens))

    def canonical(self, name):
        """Map any alias to a canonical name without changing the shared dictionary."""
        name = name.strip()
        hit = self.forms.get(_key(TOKEN.findall(name)))
        return hit[0] if hit else name

    def register_dataset_skill(self, name):
        """Extend the skill dictionary during dataset loading only, never from a request."""
        name = self.canonical(name)
        if name not in self.category:
            self.category[name] = "Other"
            self._add(name, name)
        return name

    def tokenize(self, text):
        """Return (surface, start, end). Unknown dotted tokens ('end.Next') are split."""
        out = []
        for m in TOKEN.finditer(text):
            word = m.group()
            if "." in word and word.lower() not in self.dotted:
                pos = m.start()
                for part in word.split("."):
                    if part:
                        out.append((part, pos, pos + len(part)))
                    pos += len(part) + 1
            else:
                out.append((word, m.start(), m.end()))
        return out

    def _accept(self, hit, toks, i, n, text):
        name, exact = hit
        surface, start, end = toks[i]
        if n > 1:
            return True
        if exact and surface != exact:
            return False
        if len(surface) == 1:  # "C" or "R": need list punctuation or a programming word nearby
            before, after = text[max(0, start - 2):start].strip()[-1:], text[end:end + 2].strip()[:1]
            nxt = toks[i + 1][0].lower() if i + 1 < len(toks) else ""
            prev = toks[i - 1][0].lower() if i else ""
            line_edge = not text[end:end + 1].strip("\n") or after in ",/|;)" and after != ""
            return bool(line_edge or (before and before in ",/|(:") or nxt in SINGLE_NEXT or prev in SINGLE_PREV)
        nxt = toks[i + 1][0].lower() if i + 1 < len(toks) else ""
        if surface == "excel" and nxt in ("at", "in", "as"):   # the verb, not the spreadsheet
            return False
        if surface == "Go" and nxt in ("to", "live", "through", "beyond", "above"):
            return False
        return True

    def _scan(self, text):
        """Yield (skill name or None, tokens, index, length) left to right, longest match first."""
        toks = self.tokenize(text)
        i = 0
        while i < len(toks):
            found = None
            if toks[i][0].lower() in self.first:
                for n in range(min(self.max_n, len(toks) - i), 0, -1):
                    if any(not GAP.fullmatch(text[toks[j][2]:toks[j + 1][1]]) for j in range(i, i + n - 1)):
                        continue
                    hit = self.forms.get(_key(t[0] for t in toks[i:i + n]))
                    if hit and self._accept(hit, toks, i, n, text):
                        found = (hit[0], n)
                        break
            yield (found[0] if found else None), toks, i, (found[1] if found else 1)
            i += found[1] if found else 1

    @staticmethod
    def _negated(toks, i, text):
        """Basic negation: a negation word earlier in the same clause, within 8 tokens."""
        for j in range(i - 1, max(-1, i - 9), -1):
            if CLAUSE_BREAK.search(text[toks[j][2]:toks[j + 1][1]]):
                return False
            word = toks[j][0].lower()
            if word in CONTRAST:
                return False
            if word in NEGATIONS:
                return not (word == "not" and toks[j + 1][0].lower() == "only")
        return False

    def extract(self, text):
        """Return detected skills with category and an evidence snippet, plus negated skills."""
        text = re.sub(r"n['’]t\b", " not", strip_identifiers(text))
        found, negated = {}, set()
        for name, toks, i, n in self._scan(text):
            if not name or name in found:
                continue
            if self._negated(toks, i, text):
                negated.add(name)
                continue
            start, end = toks[i][1], toks[i + n - 1][2]
            snippet = " ".join(text[max(0, start - 40):end + 40].split())
            category = self.category.get(name, "Other")
            found[name] = {"name": name, "category": category,
                           "type": "soft" if category in SOFT_CATEGORIES else "technical",
                           "evidence": snippet}
        skills = sorted(found.values(), key=lambda s: s["name"].lower())
        return {"skills": skills, "negated": sorted(negated - set(found))}

    def names(self, text, include_soft=True):
        return [s["name"] for s in self.extract(text)["skills"] if include_soft or s["type"] == "technical"]

    def matching_tokens(self, text):
        """Tokens for TF-IDF: lowercased, with every skill phrase collapsed to one canonical token."""
        out = []
        for name, toks, i, _ in self._scan(strip_identifiers(text)):
            out.append(name.lower().replace(" ", "_") if name else toks[i][0].lower())
        return out


@lru_cache(maxsize=1)
def get_extractor():
    return SkillExtractor(json.loads(settings.skills_json.read_text(encoding="utf-8")))


def extract_skills(text):
    return get_extractor().extract(text)
