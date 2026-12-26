"""Run: python -m pytest test_public.py  (real dataset, public entry point)"""
import os
import sys
from pathlib import Path
os.environ["FRONTEND_DIST"] = str(Path(__file__).parent / "frontend")   # as in a local run
sys.path.insert(0, str(Path(__file__).parent / "api"))
from fastapi.testclient import TestClient
from index import app

CV = "Fictional student. Skills: Python, Excel, Power BI. Project: built a sales dashboard."


def test_public():
    with TestClient(app) as c:
        assert "CareerPilot" in c.get("/").text
        assert c.get("/api/status").json()["dataset"]["jobs"] == 8020
        r = c.post("/api/analyze", json={"text": CV}).json()
        assert r["jobs"] and "Python" in r["skills"]
        job = r["jobs"][0]["id"]
        ws = {"saved": [job], "records": {}, "custom": []}
        assert c.post("/api/workspace/jobs", json=ws).json()["jobs"][0]["id"] == job
        # nothing one visitor sends is visible to the next
        c.put("/api/workspace", json=ws)
        assert c.get("/api/workspace").json()["saved"] == []
        assert c.post("/api/resumes", json={"title": "x", "text": CV}).status_code == 201
        assert "Fictional" not in c.get("/api/resumes").text
        assert c.get("/api/resumes/1").status_code == 404
