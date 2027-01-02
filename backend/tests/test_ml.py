"""Scoring, TF-IDF, cosine similarity, K-Means and the evaluation metrics."""
import numpy as np
import pytest
from scipy import sparse

from app.ml import evaluation, scoring
from app.ml.similarity import cosine_scores, skill_coverage, top_k
from app.ml.vectorizer import build_vectorizer
from app.services import job_matcher
from app.services.resume_analyzer import WEIGHTS, score_resume
from tests.conftest import DEMO, STUDENT


@pytest.fixture(scope="module")
def index(client):
    return job_matcher.get_index()


# ---- resume quality heuristic
def test_score_weights_sum_to_100():
    assert sum(WEIGHTS.values()) == 100


def test_strong_student_resume_is_not_penalized_for_little_experience():
    result = score_resume(STUDENT)
    assert result["score"] >= 90
    assert result["breakdown"]["Experience or Projects"] == {"points": 20, "maximum": 20}
    projects_only = STUDENT.split("Experience\n")[0] + "Skills\n" + STUDENT.split("Skills\n")[1]
    assert score_resume(projects_only)["breakdown"]["Experience or Projects"]["points"] == 20


def test_weak_resume_gets_low_score_and_actionable_feedback():
    result = score_resume("I am a hardworking team player.")
    assert result["score"] < 25
    assert {"email address", "education", "technical skills"} <= set(result["missing_information"])
    assert result["suggestions"] and result["improvement_priorities"][0]["points_available"] >= 10
    assert all(0 <= c["points"] <= c["maximum"] for c in result["breakdown"].values())


def test_scoring_is_deterministic():
    assert score_resume(STUDENT) == score_resume(STUDENT)


# ---- formulas
def test_hybrid_formula_and_bounds():
    assert scoring.hybrid_score(np.array([0.75]), np.array([0.5]))[0] == pytest.approx(0.60)
    assert scoring.hybrid_score(np.array([1.0]), np.array([1.0]))[0] == 1.0
    assert scoring.hybrid_score(np.array([0.0]), np.array([0.0]))[0] == 0.0
    assert scoring.hybrid_score(np.array([np.nan]), np.array([0.4]))[0] == pytest.approx(0.4)   # no required skills
    assert scoring.semantic_hybrid_score(np.array([0.5]), np.array([0.2]), np.array([1.0]))[0] == pytest.approx(0.6)


def test_cosine_similarity_basics():
    vectorizer = build_vectorizer(3)
    matrix = vectorizer.fit_transform(["python sql dashboards", "react css html", "python sql dashboards"])
    scores = cosine_scores(vectorizer.transform(["python sql dashboards"]), matrix)
    assert scores[0] == pytest.approx(1.0, abs=1e-5) and scores[1] == 0.0 and scores[2] == pytest.approx(scores[0])
    assert list(top_k(np.array([0.1, 0.9, 0.5]), 2)) == [1, 2]


def test_skill_coverage_handles_zero_required_skills():
    matrix = sparse.csr_matrix(np.array([[1, 1, 1, 1], [0, 0, 0, 0]], dtype=np.float32))
    coverage = skill_coverage(matrix, np.array([4.0, 0.0]), np.array([1, 1, 1, 0], dtype=np.float32))
    assert coverage[0] == 0.75 and np.isnan(coverage[1])


# ---- the fitted index
def test_vectorizer_is_fitted_once_and_reused(index):
    assert index.tfidf.shape[0] == len(index.frame) == 24
    job_matcher.recommend(DEMO)
    job_matcher.recommend(STUDENT)
    assert job_matcher.get_index() is index                      # no refit between requests
    assert np.allclose(sparse.linalg.norm(index.tfidf, axis=1), 1.0, atol=1e-5)   # L2 normalised rows


def test_tfidf_ranking_matches_the_profile():
    assert job_matcher.recommend("Data analyst building sales dashboards and monthly revenue reports", "tfidf", 3)["jobs"][0]["title"] == "Data Analyst"
    assert job_matcher.recommend("React JavaScript HTML CSS responsive accessible web interfaces", "tfidf", 3)["jobs"][0]["title"] == "Frontend Developer"


def test_different_resumes_get_different_rankings():
    a = [j["id"] for j in job_matcher.recommend("Python PyTorch NLP transformers text classification", top_n=5)["jobs"]]
    b = [j["id"] for j in job_matcher.recommend("Figma prototyping UX research usability", top_n=5)["jobs"]]
    assert a != b and a[0] != b[0]


def test_scores_stay_between_0_and_100_and_are_sorted():
    for method in ("tfidf", "hybrid", "semantic"):
        jobs = job_matcher.recommend(STUDENT, method, 24)["jobs"]
        values = [j["match_pct"] for j in jobs]
        assert all(0 <= v <= 100 for v in values) and values == sorted(values, reverse=True)
        assert all(j["explanation"] for j in jobs)


def test_semantic_falls_back_when_model_is_unavailable():
    result = job_matcher.recommend(STUDENT, "semantic", 3)
    assert result["method_requested"] == "semantic" and result["method_used"] == "hybrid" and result["note"]


def test_unrelated_text_scores_zero():
    assert job_matcher.recommend("xyzzy plugh", top_n=1)["jobs"][0]["match_pct"] == 0


# ---- K-Means
def test_kmeans_clusters_and_k_selection(index):
    selected = [row for row in index.k_report if row["selected"]]
    assert len(selected) == 1 and len(index.k_report) > 3            # several k values were evaluated
    assert len(index.clusters) == selected[0]["k"] == len(set(index.labels))
    assert sum(c["size"] for c in index.clusters) == 24
    assert all(c["keywords"] and c["label"] for c in index.clusters)
    assert all(-1 <= row["silhouette"] <= 1 and row["inertia"] > 0 for row in index.k_report)


def test_kmeans_is_reproducible(index):
    again = job_matcher.build_parts(index.frame)
    assert list(again["labels"]) == list(index.labels)


def test_similar_jobs_come_from_related_roles():
    result = job_matcher.similar_jobs("1", 5)       # Data Analyst
    titles = [job["title"] for job in result["similar"]]
    assert "Data Analyst" not in titles and len(titles) == 5
    assert {"BI Developer", "Reporting Intern", "Analytics Engineer"} & set(titles)
    assert result["cluster"]["common_skills"]


# ---- evaluation metrics
def test_ranking_metrics():
    relevance = {"a": 2, "b": 1, "c": 0, "d": 1}
    ranked = ["c", "a", "b", "x", "d"]
    assert evaluation.precision_at_k(ranked, relevance, 5) == pytest.approx(0.6)
    assert evaluation.recall_at_k(ranked, relevance, 3) == pytest.approx(2 / 3)
    assert evaluation.reciprocal_rank(ranked, relevance) == 0.5
    assert evaluation.ndcg_at_k(["a", "b", "d"], relevance, 3) == pytest.approx(1.0)
    assert 0 < evaluation.ndcg_at_k(ranked, relevance, 5) < 1
    assert evaluation.precision_recall_f1(["x", "y"], ["y", "z"]) == (0.5, 0.5, 0.5)


def test_shortlist_then_rerank_keeps_the_formula(index, monkeypatch):
    """With a small shortlist, only the most text-similar jobs are ranked, by the unchanged formula."""
    from app.config import settings
    everything = sorted(job_matcher.recommend(DEMO, "hybrid", 24)["jobs"], key=lambda j: -j["text_pct"])
    monkeypatch.setattr(settings, "candidate_pool", 5)
    result = job_matcher.recommend(DEMO, "hybrid", 24)
    assert len(result["jobs"]) == 5 and "shortlisted" in result["ranking_strategy"]
    assert {j["id"] for j in result["jobs"]} == {j["id"] for j in everything[:5]}
    for job in result["jobs"]:
        assert job["match_pct"] == pytest.approx(0.4 * job["skill_pct"] + 0.6 * job["text_pct"], abs=0.02)


def test_quality_does_not_award_education_or_experience_for_keywords_only():
    result = score_resume("Candidate Name\nSummary\nI work with education and projects, interested in internships.")
    assert result["breakdown"]["Education"]["points"] == 0
    assert result["breakdown"]["Experience or Projects"]["points"] == 0
    assert {"education", "experience or projects"} <= set(result["missing_information"])


def test_graduation_year_must_come_from_education_not_work():
    result = score_resume("Candidate Name\nEducation\nBS Artificial Intelligence | UIT University\n"
                          "Experience\nFrontend Developer | Studio North | 2026\n"
                          "- Built a dashboard")
    assert result["breakdown"]["Education"]["points"] == 8
    assert "Add your graduation (or expected graduation) year." in result["suggestions"]
