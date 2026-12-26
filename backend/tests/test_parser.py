"""Resume parsing: file formats, bad files and structured extraction."""
import pytest

from app.services.resume_parser import extract_text, parse_resume, structured_to_text
from app.utils.exceptions import AppError
from tests.conftest import STUDENT, make_docx, make_pdf


def code_of(filename, data):
    with pytest.raises(AppError) as error:
        extract_text(filename, data)
    return error.value.code


def test_pdf_extraction_multi_page_text():
    assert extract_text("cv.pdf", make_pdf(["Python developer", "SQL and Docker"])) == "Python developer\nSQL and Docker"


def test_docx_extraction_includes_tables():
    text = extract_text("cv.docx", make_docx(["Ayesha Malik"], ["Python", "SQL"]))
    assert text.split("\n") == ["Ayesha Malik", "Python", "SQL"]


def test_txt_with_special_characters():
    assert extract_text("cv.txt", "Résumé – C++ • naïve ﬁle".encode("utf-8")) == "Résumé – C++ • naïve file"
    assert "Caf" in extract_text("cv.txt", "Café".encode("cp1252"))        # non UTF-8 file still readable


def test_empty_documents():
    assert code_of("cv.txt", b"") == "EMPTY_FILE"
    assert code_of("cv.txt", b"   \n  ") == "NO_TEXT"
    assert code_of("cv.pdf", make_pdf([])) == "NO_TEXT"                      # like an image-only PDF
    assert code_of("cv.docx", make_docx()) == "NO_TEXT"


def test_invalid_formats():
    assert code_of("cv.exe", b"MZ...") == "INVALID_FILE"
    assert code_of("cv", b"text") == "INVALID_FILE"
    assert code_of("cv.pdf", b"this is not a pdf") == "CORRUPTED_FILE"       # wrong content for the extension
    assert code_of("cv.docx", b"PK\x03\x04 broken zip") == "CORRUPTED_FILE"
    assert code_of("cv.pdf", b"%PDF-1.4 truncated") == "CORRUPTED_FILE"


def test_oversized_file():
    assert code_of("cv.txt", b"a" * (5 * 1024 * 1024 + 1)) == "FILE_TOO_LARGE"


def test_password_protected_pdf():
    assert code_of("cv.pdf", make_pdf(["secret"], password="pw")) == "PASSWORD_PROTECTED"


def test_structured_fields():
    parsed = parse_resume(STUDENT)
    assert parsed["name"] == "Ayesha Malik"
    assert parsed["email"] == "ayesha.malik@example.com"
    assert parsed["phone"] == "+92 300 1234567"
    assert parsed["location"] == "Lahore, Pakistan"
    assert parsed["links"]["github"] == "github.com/ayesha-demo"
    assert parsed["links"]["linkedin"] == "linkedin.com/in/ayesha-malik-demo"
    assert parsed["summary"].startswith("Final-year BS Artificial Intelligence")
    assert [(e["degree"], e["institution"], e["graduation_date"]) for e in parsed["education"]] == [
        ("BS Artificial Intelligence", "Demo University of Technology", "2027"),
        ("Intermediate (Pre-Engineering)", "Demo College Lahore", "2023")]
    job = parsed["experience"][0]
    assert (job["title"], job["company"], job["duration_months"]) == ("Data Intern", "Demo Analytics Pvt Ltd", 3)
    assert len(job["highlights"]) == 2
    assert [p["name"] for p in parsed["projects"]] == ["Sales Dashboard", "Student Grade Predictor"]
    assert parsed["certifications"] == ["Demo Data Analytics Certificate (2025)"]
    assert parsed["languages"] == ["English", "Urdu"]
    assert {"Python", "Excel", "Power BI"} <= set(parsed["technical_skills"])
    assert parsed["soft_skills"] == ["Communication", "Teamwork"]
    assert parsed["negated_skills"] == ["Docker"] and "GitHub" not in parsed["technical_skills"]


def test_missing_information_is_never_invented():
    parsed = parse_resume("python and sql")
    for field in ("name", "email", "phone", "location", "summary", "total_experience_months"):
        assert parsed[field] is None
    for field in ("education", "experience", "projects", "certifications", "languages"):
        assert parsed[field] == []
    assert parsed["links"] == {"linkedin": None, "github": None, "portfolio": None}


def test_structured_json_round_trip():
    parsed = parse_resume(structured_to_text(parse_resume(STUDENT)))
    assert parsed["name"] == "Ayesha Malik" and parsed["experience"][0]["title"] == "Data Intern"
    assert len(parsed["education"]) == 2 and len(parsed["projects"]) == 2


def test_paragraph_descriptions_are_not_discarded():
    parsed = parse_resume("Candidate Name\nExperience\nFrontend Developer | Studio North | 2026\n"
                          "Developed a dashboard with reusable components.\nBuilt APIs in Python.")
    row = parsed["experience"][0]
    assert row["title"] == "Frontend Developer" and row["company"] == "Studio North"
    assert row["end_date"] == "2026"
    assert row["highlights"] == ["Developed a dashboard with reusable components.", "Built APIs in Python."]


def test_phone_is_contact_evidence_not_achievement_metric():
    parsed = parse_resume("Candidate Name\nProjects\nBuilt an archive of 123456789 records.")
    assert parsed["phone"] is None
    parsed = parse_resume("Candidate Name\nProjects\nBuilt an archive.\nPhone: +92 300 1234567")
    assert parsed["phone"] == "+92 300 1234567"
    assert parse_resume("Candidate Name\nProcessed 123456789 records.")["phone"] is None
