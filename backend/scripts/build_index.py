"""Build (or rebuild) the cached ML index: TF-IDF matrix, skill matrix, SVD, K-Means.

    python scripts/build_index.py              # classical index
    python scripts/build_index.py --semantic   # also download MiniLM and cache job embeddings
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import settings  # noqa: E402
from app.ml.semantic_matching import semantic  # noqa: E402
from app.services.job_matcher import get_index  # noqa: E402

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--semantic", action="store_true")
    args = parser.parse_args()
    started = time.perf_counter()
    index = get_index(force=True)
    print(f"Dataset: {settings.jobs_csv} ({len(index.frame)} jobs)")
    print(f"TF-IDF matrix: {index.tfidf.shape}, non-zeros: {index.tfidf.nnz}")
    print(f"Skills in job x skill matrix: {len(index.skill_names)}")
    print("K selection:")
    for row in index.k_report:
        print(f"  k={row['k']:>2} inertia={row['inertia']:.1f} silhouette={row['silhouette']:.4f} "
              f"sizes {row['min_cluster_size']}-{row['max_cluster_size']}{'  <- selected' if row['selected'] else ''}")
    for cluster in index.clusters:
        print(f"  cluster {cluster['cluster']:>2} ({cluster['size']:>5} jobs): {cluster['label']}")
    (settings.artifacts_dir / "clustering_report.json").write_text(
        json.dumps({"k_selection": index.k_report, "clusters": index.clusters}, indent=2), encoding="utf-8")
    print(f"Classical index built in {time.perf_counter() - started:.1f}s")
    if args.semantic:
        started = time.perf_counter()
        matrix = semantic.job_embeddings(index.hash, index.semantic_texts())
        print(f"Semantic embeddings: {None if matrix is None else matrix.shape} in {time.perf_counter() - started:.1f}s"
              f"{'' if matrix is not None else ' - unavailable: ' + str(semantic.error)}")
