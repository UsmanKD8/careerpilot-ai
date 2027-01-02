# CareerPilot AI

CV analysis and job recommendation system. Artificial Intelligence course project, UIT University.

**Group members:** Rayyan Asif, Ashar Arshad, Usman Farooqi

**Live application:** https://careerpilot-ai-nine-coral.vercel.app

## What it does

- Builds a CV, or drafts one from short notes with Google Gemini
- Reads PDF, DOCX and TXT files, finds skills and scores the CV out of 100
- Ranks 8,020 archived postings and current live jobs against the CV
- Shows matched and missing skills and a learning plan

## Methods

Dictionary-based skill extraction, TF-IDF, cosine similarity, a hybrid score (40% weighted skill score + 60% text score) and K-Means clustering. Details and measured results: [backend/AI_METHODOLOGY.md](backend/AI_METHODOLOGY.md).

## Folders

| Folder | Content |
|---|---|
| `api/` | Entry point of the online version |
| `backend/app/` | FastAPI backend, NLP and machine learning code |
| `backend/tests/` | Automated tests |
| `backend/scripts/`, `backend/notebooks/` | Dataset preparation, evaluation and explanations |
| `frontend/` | React and TypeScript frontend |

## Run locally

Needs Python 3.14 and Node.js.

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt uvicorn
cd frontend
npm ci
npm run build
cd ..
.venv\Scripts\python -m uvicorn index:app --app-dir api --port 8000
```

Then open http://localhost:8000.

Optional environment variables: `GEMINI_API_KEY` (AI draft) and `CAREERPILOT_JOOBLE_KEY_PK` (Jooble jobs). No keys are stored in this repository.

## Dataset

[xanderios/linkedin-job-postings](https://huggingface.co/datasets/xanderios/linkedin-job-postings) (MIT licence on the dataset card), postings from 2023.
