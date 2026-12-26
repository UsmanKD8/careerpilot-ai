"""Measure the real system: startup, parsing, recommendation latency, memory.

    python scripts/benchmark.py        -> prints a table and writes artifacts/benchmark.json
"""
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
started = time.perf_counter()
from app.config import settings  # noqa: E402
from app.ml.semantic_matching import semantic  # noqa: E402
from app.services import job_matcher  # noqa: E402
from app.services.resume_analyzer import analyze, score_resume  # noqa: E402
from app.services.resume_parser import extract_text, parse_resume  # noqa: E402

import_seconds = time.perf_counter() - started


def timed(function, repeat=20):
    function()                                   # warm-up
    runs = []
    for _ in range(repeat):
        began = time.perf_counter()
        function()
        runs.append((time.perf_counter() - began) * 1000)
    return {"median_ms": round(statistics.median(runs), 2), "p95_ms": round(sorted(runs)[int(0.95 * len(runs)) - 1], 2)}


def memory_mb():
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / 1024 ** 2, 1)
    except ImportError:
        return None


if __name__ == "__main__":
    text = (settings.data_dir / "samples" / "sample_resume_student.txt").read_text(encoding="utf-8")
    began = time.perf_counter()
    index = job_matcher.get_index()
    index_load = time.perf_counter() - began
    from tests.conftest import make_pdf
    pdf = make_pdf([line for line in text.split("\n") if line.strip()])
    result = {
        "dataset_jobs": len(index.frame), "tfidf_shape": list(index.tfidf.shape), "tfidf_nonzeros": int(index.tfidf.nnz),
        "dataset_csv_mb": round(settings.jobs_csv.stat().st_size / 1024 ** 2, 1),
        "index_artifact_mb": round(sum(f.stat().st_size for f in settings.artifacts_dir.glob("index_*.joblib")) / 1024 ** 2, 1),
        "import_seconds": round(import_seconds, 2), "index_load_seconds": round(index_load, 2),
        "memory_after_index_mb": memory_mb(),
        "pdf_text_extraction": timed(lambda: extract_text("cv.pdf", pdf)),
        "resume_parsing": timed(lambda: parse_resume(text)),
        "resume_scoring": timed(lambda: score_resume(text)),
        "recommend_tfidf": timed(lambda: job_matcher.recommend(text, "tfidf")),
        "recommend_hybrid": timed(lambda: job_matcher.recommend(text, "hybrid")),
        "analyze_full_report": timed(lambda: analyze(text)),
        "similar_jobs": timed(lambda: job_matcher.similar_jobs(index.frame.id[0])),
    }
    began = time.perf_counter()
    first = job_matcher.recommend(text, "semantic")
    result["semantic_available"] = first["method_used"] == "semantic"
    if result["semantic_available"]:
        result["semantic_model_load_seconds"] = round(time.perf_counter() - began, 2)
        result["recommend_semantic"] = timed(lambda: job_matcher.recommend(text, "semantic"), repeat=10)
    else:
        result["semantic_note"] = semantic.error
    result["memory_end_mb"] = memory_mb()
    settings.artifacts_dir.mkdir(exist_ok=True)
    (settings.artifacts_dir / "benchmark.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
