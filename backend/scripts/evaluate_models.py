"""Compare the matching approaches and measure skill extraction and clustering.

    python scripts/evaluate_models.py

Writes artifacts/evaluation/results.json, report.md and two charts. Every number in the
report is computed here; nothing is typed in by hand.

Two ranking test beds (see data/samples/eval/eval_set.json):
  A. "sample"  - the 24 fictional sample jobs with graded relevance labels per resume.
  B. "real"    - the processed real dataset. Relevance = the job's category (derived from the
                 job TITLE). To avoid leakage the title is REMOVED from the matching text here.
"""
import json
import sys
import time
from pathlib import Path

import matplotlib
import numpy as np
from sklearn.feature_extraction.text import CountVectorizer

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import settings  # noqa: E402
from app.ml import evaluation as ev, scoring  # noqa: E402
from app.ml.preprocessing import tokenize  # noqa: E402
from app.ml.semantic_matching import semantic  # noqa: E402
from app.ml.similarity import cosine_scores, skill_coverage  # noqa: E402
from app.ml.vectorizer import build_vectorizer, job_text  # noqa: E402
from app.services.job_matcher import get_index, shortlist, skill_matrix_of  # noqa: E402
from app.services.skill_extractor import get_extractor  # noqa: E402
from app.utils.dataset import load_jobs  # noqa: E402

OUT = settings.artifacts_dir / "evaluation"
EVAL = json.loads((settings.data_dir / "samples" / "eval" / "eval_set.json").read_text(encoding="utf-8"))
METRICS = ["P@5", "P@10", "R@5", "R@10", "MRR", "NDCG@10"]
LABELS = {"keyword": "Keyword overlap (Jaccard)", "tfidf": "TF-IDF + cosine", "skills_only": "Skill coverage only",
          "hybrid_all": "Hybrid 0.60/0.40, all jobs scored", "hybrid": "Hybrid 0.60/0.40, shortlist + re-rank (app default)",
          "semantic_all": "Semantic hybrid, all jobs scored", "semantic": "Semantic hybrid, shortlist + re-rank (app)"}
POOL = settings.candidate_pool


def pretokenize(texts):
    """Run our tokenizer once; the vectorizers below then just split on spaces (fast to refit)."""
    return [" ".join(tokenize(t)) for t in texts]


def metrics_for(ranked, relevance):
    return {"P@5": ev.precision_at_k(ranked, relevance, 5), "P@10": ev.precision_at_k(ranked, relevance, 10),
            "R@5": ev.recall_at_k(ranked, relevance, 5), "R@10": ev.recall_at_k(ranked, relevance, 10),
            "MRR": ev.reciprocal_rank(ranked, relevance), "NDCG@10": ev.ndcg_at_k(ranked, relevance, 10)}


class Bed:
    """One corpus prepared for all methods."""
    def __init__(self, frame, include_title, embeddings=None, **vectorizer_overrides):
        self.frame, self.ids = frame, list(frame.id)
        self.tokens = pretokenize(job_text(t, d, r, include_title)
                                  for t, d, r in zip(frame.title, frame.description, frame.required))
        self.fit(**vectorizer_overrides)
        self.binary = CountVectorizer(tokenizer=str.split, token_pattern=None, lowercase=False, binary=True)
        self.bag = self.binary.fit_transform(self.tokens).tocsr().astype(np.float32)
        self.bag_sizes = np.asarray(self.bag.sum(axis=1)).ravel()
        self.skill_names, self.skill_matrix = skill_matrix_of(frame)
        self.n_required = np.asarray(self.skill_matrix.sum(axis=1)).ravel()
        self.embeddings = embeddings

    def fit(self, **overrides):
        self.vectorizer = build_vectorizer(len(self.tokens), tokenizer=str.split, **overrides)
        self.tfidf = self.vectorizer.fit_transform(self.tokens).tocsr()

    def scores(self, resume, method, pool=POOL, w_skill=settings.w_skill):
        """Scores for every job. Methods ending in _all score all jobs; `hybrid` and `semantic`
        first shortlist the `pool` most text-similar jobs (like the app), others get -1."""
        query = " ".join(tokenize(resume))
        if method == "keyword":            # |A n B| / |A u B| on token sets, no weighting
            q = self.binary.transform([query]).astype(np.float32)
            inter = np.asarray((self.bag @ q.T).todense()).ravel()
            return inter / np.maximum(self.bag_sizes + q.sum() - inter, 1)
        similarity = cosine_scores(self.vectorizer.transform([query]), self.tfidf)
        if method == "tfidf":
            return similarity
        have = set(get_extractor().names(resume))
        vector = np.array([1.0 if s in have else 0.0 for s in self.skill_names], dtype=np.float32)
        coverage = skill_coverage(self.skill_matrix, self.n_required, vector)
        if method == "skills_only":
            return np.nan_to_num(coverage)
        sem = None
        if method.startswith("hybrid"):
            final = scoring.hybrid_score(coverage, similarity, w_skill, 1 - w_skill)
        else:
            sem = np.clip(self.embeddings @ semantic.encode([resume])[0], 0, 1)
            final = scoring.semantic_hybrid_score(sem, similarity, coverage, settings.w_sem, settings.w_sem_tfidf,
                                                  settings.w_sem_skill)
        if method.endswith("_all") or not 0 < pool < len(final):
            return final
        keep = shortlist({"similarity": similarity, "semantic": sem}, np.ones(len(final), dtype=bool), pool)
        return np.where(keep, final, -1.0)

    def evaluate(self, relevance_of, methods, **options):
        """Mean metrics per method + per-profile detail + average scoring time."""
        out = {}
        for method in methods:
            rows, seconds, tops = [], [], {}
            for profile in EVAL["profiles"]:
                started = time.perf_counter()
                scores = self.scores(profile["resume"], method, **options)
                seconds.append(time.perf_counter() - started)
                ranked = [self.ids[i] for i in np.argsort(-scores, kind="stable")[:50]]
                rows.append({"profile": profile["id"], **metrics_for(ranked, relevance_of(profile))})
                tops[profile["id"]] = [self.frame.title[self.ids.index(j)] for j in ranked[:5]]
            out[method] = {"mean": {m: float(np.mean([r[m] for r in rows])) for m in METRICS},
                           "per_profile": rows, "avg_ms": float(np.mean(seconds) * 1000), "top5_titles": tops}
        return out


def category_relevance(frame):
    def relevance_of(profile):
        grades = profile["category_relevance"]
        return {job_id: grades[c] for job_id, c in zip(frame.id, frame.category) if c in grades}
    return relevance_of


def evaluate_skills():
    extractor, rows, tp, fp, fn = get_extractor(), [], 0, 0, 0
    for item in EVAL["skill_extraction"]:
        predicted, gold = set(extractor.names(item["text"])), set(item["skills"])
        precision, recall, f1 = ev.precision_recall_f1(predicted, gold)
        tp, fp, fn = tp + len(predicted & gold), fp + len(predicted - gold), fn + len(gold - predicted)
        rows.append({"text": item["text"], "false_positives": sorted(predicted - gold),
                     "false_negatives": sorted(gold - predicted), "precision": precision, "recall": recall, "f1": f1})
    micro_p, micro_r = tp / (tp + fp), tp / (tp + fn)
    return {"examples": len(rows), "gold_skills": tp + fn, "true_positives": tp, "false_positives": fp,
            "false_negatives": fn,
            "micro": {"precision": micro_p, "recall": micro_r, "f1": 2 * micro_p * micro_r / (micro_p + micro_r)},
            "macro": {k: float(np.mean([r[k] for r in rows])) for k in ("precision", "recall", "f1")},
            "errors": [r for r in rows if r["false_positives"] or r["false_negatives"]]}


def table(results, methods):
    lines = ["| Method | " + " | ".join(METRICS) + " | Avg time (ms) |", "|---|" + "---|" * (len(METRICS) + 1)]
    for m in methods:
        lines.append(f"| {LABELS[m]} | " + " | ".join(f"{results[m]['mean'][k]:.3f}" for k in METRICS)
                     + f" | {results[m]['avg_ms']:.1f} |")
    return "\n".join(lines)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    index = get_index()
    is_sample = settings.jobs_csv == settings.sample_csv
    methods = ["keyword", "tfidf", "skills_only", "hybrid_all", "hybrid"]
    has_semantic = semantic.load(allow_download=True) is not None
    semantic_methods = ["semantic_all", "semantic"] * has_semantic
    results = {"semantic_available": has_semantic, "semantic_error": semantic.error,
               "profiles": [{"id": p["id"], "label": p["label"]} for p in EVAL["profiles"]]}

    # ---- A. sample corpus, hand-written graded labels (titles kept: labels do not come from titles)
    sample = load_jobs(settings.sample_csv)
    emb = semantic.encode([f"{t}. {d}" for t, d in zip(sample.title, sample.description)]) if has_semantic else None
    bed_a = Bed(sample, include_title=True, embeddings=emb)
    results["sample"] = {"jobs": len(sample),
                         "methods": bed_a.evaluate(lambda p: p["sample_relevance"], methods + semantic_methods),
                         "note": f"Only 24 jobs, fewer than the shortlist size ({POOL}), so the shortlist has no effect here."}

    # ---- B. real corpus, category labels, title removed from the matching text
    if not is_sample:
        frame = index.frame
        cache = OUT / f"embeddings_notitle_{index.hash}.npy"
        emb = None
        if has_semantic:
            emb = np.load(cache) if cache.exists() else semantic.encode(d[:1000] for d in frame.description)
            np.save(cache, emb)
        bed_b = Bed(frame, include_title=False, embeddings=emb)
        relevance_of = category_relevance(frame)
        results["real"] = {"jobs": len(frame), "source": sorted(set(frame.source)),
                           "relevant_jobs_per_profile": {p["id"]: len(relevance_of(p)) for p in EVAL["profiles"]},
                           "methods": bed_b.evaluate(relevance_of, methods + semantic_methods)}
        # How the hybrid result depends on the shortlist size and on the skill weight
        results["pool_study"] = [
            {"pool": pool or "all jobs", **{k: v for k, v in bed_b.evaluate(relevance_of, ["hybrid"], pool=pool)["hybrid"]["mean"].items()
                                           if k in ("P@10", "MRR", "NDCG@10")}} for pool in (0, 1000, 500, 200, 100, 50)]
        results["weight_sweep"] = [
            {"w_skill": w, "w_tfidf": round(1 - w, 1),
             "NDCG@10 all jobs": bed_b.evaluate(relevance_of, ["hybrid_all"], w_skill=w)["hybrid_all"]["mean"]["NDCG@10"],
             "NDCG@10 shortlist": bed_b.evaluate(relevance_of, ["hybrid"], w_skill=w)["hybrid"]["mean"]["NDCG@10"]}
            for w in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)]
        # TF-IDF parameter study (TF-IDF + cosine only)
        study = []
        for name, params in [("unigrams + bigrams, sublinear tf, min_df=2, max_df=0.8, 50k terms (used)", {}),
                             ("unigrams only", {"ngram_range": (1, 1)}),
                             ("raw term frequency (no sublinear)", {"sublinear_tf": False}),
                             ("min_df=1", {"min_df": 1}), ("min_df=5", {"min_df": 5}),
                             ("max_df=1.0 (keep very common terms)", {"max_df": 1.0}),
                             ("vocabulary capped at 10k terms", {"max_features": 10000})]:
            bed_b.fit(**params)
            mean = bed_b.evaluate(relevance_of, ["tfidf"])["tfidf"]["mean"]
            study.append({"setting": name, "vocabulary": len(bed_b.vectorizer.vocabulary_),
                          "P@10": mean["P@10"], "MRR": mean["MRR"], "NDCG@10": mean["NDCG@10"]})
        results["tfidf_parameter_study"] = study

    # ---- C. skill extraction, D. clustering
    results["skill_extraction"] = evaluate_skills()
    selected = next(r for r in index.k_report if r["selected"])
    sizes = sorted(c["size"] for c in index.clusters)
    results["clustering"] = {"dataset_jobs": len(index.frame), "k_selection": index.k_report,
                             "selected_k": selected["k"], "silhouette": selected["silhouette"],
                             "cluster_sizes": {"min": sizes[0], "median": int(np.median(sizes)), "max": sizes[-1]},
                             "clusters": [{"cluster": c["cluster"], "size": c["size"], "label": c["label"]} for c in index.clusters]}
    (OUT / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")

    # ---- charts
    beds = [b for b in ("sample", "real") if b in results]
    figure, axes = plt.subplots(1, len(beds), figsize=(7 * len(beds), 4.2), squeeze=False)
    for axis, bed in zip(axes[0], beds):
        used = list(results[bed]["methods"])
        x, width = np.arange(len(used)), 0.27
        for offset, metric in enumerate(("P@5", "MRR", "NDCG@10")):
            axis.bar(x + (offset - 1) * width, [results[bed]["methods"][m]["mean"][metric] for m in used], width, label=metric)
        axis.set_xticks(x, [LABELS[m].split(" (")[0].replace(", ", ",\n").replace(" + cosine", "\n+ cosine") for m in used], fontsize=6.5)
        axis.set_ylim(0, 1.05)
        axis.set_title(f"{'A. Sample corpus' if bed == 'sample' else 'B. Real corpus'} ({results[bed]['jobs']} jobs, 8 resumes)")
        axis.legend()
    figure.tight_layout()
    figure.savefig(OUT / "ranking_comparison.png", dpi=130)
    figure, (left, right) = plt.subplots(1, 2, figsize=(11, 3.8))
    ks = [r["k"] for r in index.k_report]
    left.plot(ks, [r["inertia"] for r in index.k_report], marker="o")
    left.set(title="Elbow method: inertia vs k", xlabel="k", ylabel="within-cluster sum of squares")
    right.plot(ks, [r["silhouette"] for r in index.k_report], marker="o", color="tab:green")
    right.axvline(selected["k"], linestyle="--", color="gray")
    right.set(title=f"Silhouette vs k (selected k={selected['k']})", xlabel="k", ylabel="silhouette score")
    figure.tight_layout()
    figure.savefig(OUT / "clustering_k_selection.png", dpi=130)

    # ---- report
    skills = results["skill_extraction"]
    report = ["# Model evaluation report", "",
              "Generated by `scripts/evaluate_models.py`. All numbers below were computed by that script.", "",
              "**Read this first.** The 8 test resumes are synthetic and the relevance labels were written by the AI "
              "coding assistant, not by recruiters. With 8 queries the differences between methods are indicative, "
              "not statistically significant. Nothing here is a claim of validated real-world accuracy.", "",
              f"Semantic model available: **{has_semantic}**" + ("" if has_semantic else f" ({semantic.error})"), "",
              "## A. Sample corpus (24 fictional jobs, graded labels per resume)", "",
              table(results["sample"]["methods"], list(results["sample"]["methods"])), "", results["sample"]["note"], ""]
    if "real" in results:
        real = results["real"]
        report += [f"## B. Real corpus ({real['jobs']} LinkedIn postings, category labels, title removed from matching text)", "",
                   "A job counts as relevant when its category (derived from its title) is a target (2) or related (1) "
                   "category for the resume. Because hundreds of jobs are relevant per resume, Recall@k is small by "
                   "construction; Precision@k, MRR and NDCG@10 are the meaningful columns.", "",
                   table(real["methods"], list(real["methods"])), "",
                   "Relevant jobs per resume: " + ", ".join(f"{k}={v}" for k, v in real["relevant_jobs_per_profile"].items()), "",
                   "### NDCG@10 per resume (real corpus)", "",
                   "| Resume | " + " | ".join(m for m in real["methods"]) + " |",
                   "|---|" + "---|" * len(real["methods"])]
        for i, profile in enumerate(EVAL["profiles"]):
            report.append(f"| {profile['label']} | " + " | ".join(
                f"{real['methods'][m]['per_profile'][i]['NDCG@10']:.3f}" for m in real["methods"]) + " |")
        report += ["", "### TF-IDF parameter study (TF-IDF + cosine, real corpus)", "",
                   "| Setting | Vocabulary | P@10 | MRR | NDCG@10 |", "|---|---|---|---|---|"]
        report += [f"| {s['setting']} | {s['vocabulary']} | {s['P@10']:.3f} | {s['MRR']:.3f} | {s['NDCG@10']:.3f} |"
                   for s in results["tfidf_parameter_study"]]
        report += ["", f"### Shortlist size study (hybrid 0.60/0.40, real corpus; the app uses {POOL})", "",
                   "| Jobs shortlisted by text similarity | P@10 | MRR | NDCG@10 |", "|---|---|---|---|"]
        report += [f"| {s['pool']} | {s['P@10']:.3f} | {s['MRR']:.3f} | {s['NDCG@10']:.3f} |" for s in results["pool_study"]]
        report += ["", "### Weight sweep (hybrid, real corpus)", "",
                   "| Skill weight | TF-IDF weight | NDCG@10, all jobs scored | NDCG@10, shortlist + re-rank |", "|---|---|---|---|"]
        report += [f"| {s['w_skill']:.1f} | {s['w_tfidf']:.1f} | {s['NDCG@10 all jobs']:.3f} | {s['NDCG@10 shortlist']:.3f} |"
                   for s in results["weight_sweep"]]
        report += ["", "The sweep is shown for transparency. The weights were NOT tuned on these 8 resumes "
                   "(the set is far too small); the app keeps the specified 0.60 / 0.40."]
        hybrid = real["methods"]["hybrid"]
        worst = min(hybrid["per_profile"], key=lambda r: r["NDCG@10"])
        report += ["", "### Error analysis (ranking)", "",
                   "Top 5 when ALL jobs are scored with the hybrid formula (no shortlist), to show the failure it fixes:", "",
                   *(f"- **{p}**: {'; '.join(t)}" for p, t in real["methods"]["hybrid_all"]["top5_titles"].items()), "",
                   f"Weakest resume for the app's hybrid method: **{worst['profile']}** (NDCG@10 = {worst['NDCG@10']:.3f}). "
                   f"Its top 5 results were: {'; '.join(hybrid['top5_titles'][worst['profile']])}.", "",
                   "Top 5 results of the app's hybrid method (shortlist + re-rank) per resume:", ""]
        report += [f"- **{p}**: {'; '.join(t)}" for p, t in hybrid["top5_titles"].items()]
    report += ["", "## C. Skill extraction", "",
               f"{skills['examples']} labeled sentences, {skills['gold_skills']} gold skills "
               f"(TP={skills['true_positives']}, FP={skills['false_positives']}, FN={skills['false_negatives']}).", "",
               "| Average | Precision | Recall | F1 |", "|---|---|---|---|",
               *(f"| {k} | {skills[k]['precision']:.3f} | {skills[k]['recall']:.3f} | {skills[k]['f1']:.3f} |" for k in ("micro", "macro")),
               "", "Errors:", ""]
    report += [f"- \"{e['text']}\" - wrongly found: {e['false_positives'] or 'none'}; missed: {e['false_negatives'] or 'none'}"
               for e in skills["errors"]]
    cl = results["clustering"]
    report += ["", f"## D. K-Means clustering ({cl['dataset_jobs']} jobs)", "",
               "| k | Inertia | Silhouette | Smallest cluster | Largest cluster | Selected |", "|---|---|---|---|---|---|"]
    report += [f"| {r['k']} | {r['inertia']:.1f} | {r['silhouette']:.4f} | {r['min_cluster_size']} | {r['max_cluster_size']} | "
               f"{'yes' if r['selected'] else ''} |" for r in cl["k_selection"]]
    report += ["", f"Selected k = {cl['selected_k']} (silhouette {cl['silhouette']:.4f}); cluster sizes "
               f"min/median/max = {cl['cluster_sizes']['min']}/{cl['cluster_sizes']['median']}/{cl['cluster_sizes']['max']}.",
               "", "Charts: `ranking_comparison.png`, `clustering_k_selection.png`.", ""]
    (OUT / "report.md").write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main()
