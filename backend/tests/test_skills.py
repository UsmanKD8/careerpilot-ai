"""Skill extraction: aliases, multi-word skills, technical punctuation, negation."""
import pytest

from app.services.skill_extractor import extract_skills, get_extractor


def names(text):
    return [s["name"] for s in extract_skills(text)["skills"]]


def test_knowledge_base_is_large_and_categorized():
    extractor = get_extractor()
    assert len(extractor.category) >= 300
    assert len(set(extractor.category.values())) >= 22


@pytest.mark.parametrize("alias, skill", [
    ("JS", "JavaScript"), ("ML", "Machine Learning"), ("DL", "Deep Learning"),
    ("NLP", "Natural Language Processing"), ("Postgres", "PostgreSQL"), ("Sklearn", "Scikit-learn"),
    ("PowerBI", "Power BI"), ("k8s", "Kubernetes"), ("nodejs", "Node.js"), ("GCP", "Google Cloud")])
def test_aliases_and_abbreviations(alias, skill):
    assert names(f"Worked with {alias} on a project") == [skill]


def test_case_insensitive_and_no_duplicates():
    assert names("python PYTHON Python, power bi and POWER BI") == ["Power BI", "Python"]


def test_multi_word_skills():
    found = names("Experience in machine learning, natural language processing and data visualization")
    assert found == ["Data Visualization", "Machine Learning", "Natural Language Processing"]


def test_technical_punctuation_is_preserved():
    assert names("C++, C#, .NET, Node.js, CI/CD, PL/SQL and A/B testing") == [
        ".NET", "A/B Testing", "C#", "C++", "CI/CD", "Node.js", "PL/SQL"]


def test_similar_names_are_distinguished():
    assert names("JavaScript and MySQL") == ["JavaScript", "MySQL"]          # not Java, not SQL
    assert names("Java and SQL") == ["Java", "SQL"]
    assert names("React Native apps") == ["React Native"]                     # not React
    assert names("React and React Native") == ["React", "React Native"]
    assert names("Languages: C, C++, C#") == ["C", "C#", "C++"]


def test_email_and_links_are_not_skills():
    assert names("python@example.org github.com/someone https://react.dev/learn") == []


def test_ambiguous_words():
    assert names("I excel at teamwork") == ["Teamwork"]          # the verb is not Excel
    assert names("Advanced Excel user") == ["Excel"]
    assert names("John C. Smith likes to go to market") == []    # initial + verb, not C / Go


def test_negation():
    result = extract_skills("No experience with Docker or Kubernetes, but strong in Python. I haven't used AWS.")
    assert [s["name"] for s in result["skills"]] == ["Python"]
    assert result["negated"] == ["AWS", "Docker", "Kubernetes"]


def test_evidence_category_and_no_proficiency():
    skill = extract_skills("Built dashboards in Power BI for the sales team. Power BI Power BI Power BI")["skills"]
    power_bi = next(s for s in skill if s["name"] == "Power BI")
    assert power_bi["category"] == "Business Intelligence" and "Power BI" in power_bi["evidence"]
    assert set(power_bi) == {"name", "category", "type", "evidence"}   # no level / count / proficiency field
