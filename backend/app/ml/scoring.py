"""Final match formulas. Every input is on a 0-1 scale; results are 0-1 (multiply by 100 for %)."""
import numpy as np


def _weighted(parts):
    """Weighted average of (weight, values) pairs. NaN parts are skipped and the remaining
    weights are re-normalised, e.g. a job with no required skills is scored on text only."""
    total = np.zeros_like(np.asarray(parts[0][1], dtype=float))
    weight_sum = np.zeros_like(total)
    for weight, values in parts:
        values = np.asarray(values, dtype=float)
        ok = ~np.isnan(values)
        total[ok] += weight * values[ok]
        weight_sum[ok] += weight
    return np.clip(np.divide(total, weight_sum, out=np.zeros_like(total), where=weight_sum > 0), 0.0, 1.0)


def hybrid_score(coverage, similarity, w_skill=0.40, w_tfidf=0.60):
    """Final Match = 0.40 x weighted skill score + 0.60 x relative text score."""
    return _weighted([(w_skill, coverage), (w_tfidf, similarity)])


def semantic_hybrid_score(semantic, similarity, coverage, w_sem=0.40, w_tfidf=0.25, w_skill=0.35):
    """Experimental: 0.40 x Semantic + 0.25 x TF-IDF + 0.35 x Skill Coverage."""
    return _weighted([(w_sem, semantic), (w_tfidf, similarity), (w_skill, coverage)])
