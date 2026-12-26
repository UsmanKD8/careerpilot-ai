"""Test setup: a temporary database, the small bundled sample dataset and a temporary artifacts folder.
Environment variables are set BEFORE the app is imported."""
import os
import tempfile
from io import BytesIO
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="careerpilot_test_"))
BACKEND = Path(__file__).resolve().parent.parent
os.environ.update(DATABASE_URL=f"sqlite:///{(TMP / 'test.db').as_posix()}",
                  JOBS_CSV=str(BACKEND / "data" / "samples" / "jobs_sample.csv"),
                  ARTIFACTS_DIR=str(TMP / "artifacts"), GEMINI_API_KEY="")

import pytest  # noqa: E402
from docx import Document  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from reportlab.pdfgen.canvas import Canvas  # noqa: E402

STUDENT = (BACKEND / "data" / "samples" / "sample_resume_student.txt").read_text(encoding="utf-8")
DEMO = "Fictional student. Skills: Python, Excel, Power BI. Project: built a sales dashboard."   # no SQL


@pytest.fixture(scope="session")
def client():
    from app.main import app
    with TestClient(app) as test_client:
        yield test_client


def make_pdf(lines, password=None):
    buffer = BytesIO()
    pdf = Canvas(buffer, encrypt=password)
    for i, line in enumerate(lines):
        pdf.drawString(40, 780 - 16 * i, line)
    pdf.save()
    return buffer.getvalue()


def make_docx(paragraphs=(), table_cells=()):
    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    if table_cells:
        table = document.add_table(rows=1, cols=len(table_cells))
        for cell, text in zip(table.rows[0].cells, table_cells):
            cell.text = text
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()
