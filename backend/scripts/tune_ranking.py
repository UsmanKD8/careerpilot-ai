"""Choose the hybrid formula on the tuning CVs, then measure it once on the separate test CVs.

    python scripts/tune_ranking.py
Job titles are removed from the matching text, because the relevance labels come from the titles.
"""
import itertools
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import settings  # noqa: E402
from app.ml import evaluation as ev  # noqa: E402
from app.ml.preprocessing import tokenize  # noqa: E402
from app.ml.vectorizer import build_vectorizer, job_text  # noqa: E402
from app.services.job_matcher import skill_matrix_of  # noqa: E402
from app.services.skill_extractor import get_extractor  # noqa: E402
from app.utils.dataset import load_jobs  # noqa: E402

D = settings.data_dir / "samples" / "eval"
SETS = json.loads((D / "ranking_sets.json").read_text(encoding="utf-8"))
OLD = json.loads((D / "eval_set.json").read_text(encoding="utf-8"))["profiles"]
frame = load_jobs(settings.jobs_csv)
ids, cats = list(frame.id), np.array(frame.category)
tokens = [" ".join(tokenize(job_text("", d, r, False))) for d, r in zip(frame.description, frame.required)]
vec = build_vectorizer(len(tokens), tokenizer=str.split)
X = vec.fit_transform(tokens).tocsr()
names, S = skill_matrix_of(frame)
df = np.asarray(S.sum(axis=0)).ravel()
idf = np.log((1 + len(frame)) / (1 + df))
n_req, n_idf = np.asarray(S.sum(axis=1)).ravel(), np.asarray(S @ idf).ravel()


def signals(cv):
    q = vec.transform([" ".join(tokenize(cv))])
    sim = np.asarray((X @ q.T).todense()).ravel()
    have = set(get_extractor().names(cv))
    v = np.array([float(s in have) for s in names])
    return {"q": q, "sim": sim, "cov": (S @ v) / n_req, "hit": S @ (v * idf)}


def feedback(s, k, beta):
    """Pseudo-relevance feedback: add the average of the k most similar jobs to the query."""
    if not beta:
        return s["sim"]
    top = np.argsort(-s["sim"], kind="stable")[:k]
    extra = np.asarray(X[top].mean(axis=0)).ravel()
    q = np.asarray(s["q"].todense()).ravel() + beta * extra
    return np.asarray(X @ (q / np.linalg.norm(q))).ravel()


def final(s, w, pool, k, beta, smooth):
    text = feedback(s, k, beta)
    skill = s["cov"] if smooth is None else s["hit"] / (n_idf + smooth)
    score = w * skill + (1 - w) * text / max(text.max(), 1e-9)
    if pool:
        keep = np.zeros(len(score), bool)
        keep[np.argsort(-text, kind="stable")[:pool]] = True
        score = np.where(keep, score, -1)
    return score


def old(s, *_):
    score = 0.6 * s["cov"] + 0.4 * s["sim"]
    keep = np.zeros(len(score), bool)
    keep[np.argsort(-s["sim"], kind="stable")[:200]] = True
    return np.where(keep, score, -1)


def measure(profiles, scorer):
    out = []
    for p, s in profiles:
        rel = {j: p["category_relevance"][c] for j, c in zip(ids, cats) if c in p["category_relevance"]}
        ranked = [ids[i] for i in np.argsort(-scorer(s), kind="stable")[:10]]
        out.append([ev.precision_at_k(ranked, rel, 5), ev.precision_at_k(ranked, rel, 10), ev.ndcg_at_k(ranked, rel, 10)])
    return np.array(out)


def show(name, r):
    print(f"{name:34} P@5 {r[:,0].mean():.3f}  P@10 {r[:,1].mean():.3f}  NDCG@10 {r[:,2].mean():.3f}", flush=True)


prep = lambda ps: [(p, signals(p["resume"])) for p in ps]  # noqa: E731
tune = prep(SETS["tuning"])
print("== TUNING (16 CVs)")
show("TF-IDF", measure(tune, lambda s: s["sim"])); show("Old hybrid", measure(tune, old))
# A hybrid must use skills: weight at least 0.2, so the result stays explainable.
grid = list(itertools.product((0.2, 0.3, 0.4, 0.5, 0.6), (50, 100, 200), ((0, 0), (10, .5), (20, .5), (20, 1.0)), (None, 0.0, 5.0, 10.0, 20.0)))
results = sorted(((measure(tune, lambda s: final(s, w, p, k, b, sm))[:, 2].mean(), (w, p, k, b, sm)) for w, p, (k, b), sm in grid), key=lambda r: -r[0])
for r in results[:12]:
    print(f"  {r[0]:.3f} w_skill={r[1][0]} pool={r[1][1]} feedback_k={r[1][2]} beta={r[1][3]} smooth={r[1][4]}")
best = results[0][1]
print("CHOSEN", best)
report = {}
for name, ps in (("NEW TEST (16 CVs)", SETS["test"]), ("ORIGINAL TEST (8 CVs)", OLD)):
    data = prep(ps); print("==", name)
    a = measure(data, lambda s: s["sim"]); b = measure(data, old); c = measure(data, lambda s: final(s, *best))
    show("TF-IDF", a); show("Old hybrid", b); show("New hybrid", c)
    report[name] = (a, b, c)
print("== ALL 24 TEST CVs")
A, B, C = (np.vstack([report[n][i] for n in report]) for i in range(3))
show("TF-IDF", A); show("Old hybrid", B); show("New hybrid", C)
rng = np.random.default_rng(42)
for label, base in (("old hybrid", B), ("TF-IDF", A)):
    d = C[:, 2] - base[:, 2]; boot = d[rng.integers(0, len(d), (10000, len(d)))].mean(axis=1)
    print(f"New hybrid minus {label}: {d.mean():+.3f}, 95% bootstrap interval {np.percentile(boot,2.5):+.3f} to {np.percentile(boot,97.5):+.3f}, better on {int((d>0).sum())}, worse on {int((d<0).sum())}")
