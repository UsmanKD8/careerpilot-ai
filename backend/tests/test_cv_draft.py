import json

import httpx
import pytest

from app.config import settings
from app.services import cv_draft

NOTES = "BS AI student at UIT, 3rd semester. Know Python and SQL. Made a chatbot. FSc 2022-2024. me@example.com 0300 1234567"
RAW = {"title": "AI Student", "summary": "BS AI student. Has 5 years of experience.", "skills": ["Python", "SQL", "Docker"],
       "experience": [], "education": [{"title": "BS AI", "subtitle": "UIT", "date": "2024 - 2028", "description": ""}],
       "projects": [{"title": "Chatbot", "subtitle": "Python", "date": "", "description": "- Built a chatbot.\n- Served 900 users."}]}


def answer(status=200, body=None):
    return httpx.Response(status, json=body or {"candidates": [{"content": {"parts": [{"text": json.dumps(RAW)}]}}]},
                          request=httpx.Request("POST", "https://example.test"))


def post(client, consent=True):
    return client.post("/api/ai/draft-cv", json={"notes": NOTES, "consent_external_ai": consent})


def test_needs_consent_and_key(client, monkeypatch):
    monkeypatch.setattr(cv_draft.httpx, "post", lambda *a, **k: pytest.fail("must not call the AI service"))
    assert post(client).json()["code"] == "AI_NOT_CONFIGURED"
    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-real")
    assert post(client, False).json()["code"] == "CONSENT_REQUIRED"


def test_draft_drops_invented_facts_and_hides_contacts(client, monkeypatch):
    sent = {}
    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-real")
    monkeypatch.setattr(cv_draft.httpx, "post", lambda url, **k: sent.update(k["json"]) or answer())
    draft = post(client).json()
    assert draft["skills"] == ["Python", "SQL"]
    assert draft["summary"] == "BS AI student."
    assert draft["education"][0] == {"title": "BS AI", "subtitle": "UIT", "date": "", "description": ""}
    assert draft["projects"][0]["description"] == "- Built a chatbot."
    assert "2022 to 2024" in json.dumps(sent)
    assert "me@example.com" not in json.dumps(sent) and "1234567" not in json.dumps(sent)


@pytest.mark.parametrize("reply,code", [(answer(429), "AI_LIMIT"), (answer(500), "AI_UNAVAILABLE"),
                                        (answer(200, {"candidates": []}), "AI_UNAVAILABLE")])
def test_service_failures(client, monkeypatch, reply, code):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key-not-real")
    monkeypatch.setattr(cv_draft.httpx, "post", lambda *a, **k: reply)
    assert post(client).json()["code"] == code
