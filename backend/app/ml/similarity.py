"""Vectorised similarity helpers (sparse matrices + NumPy)."""
import numpy as np


def cosine_scores(query, matrix):
    """Cosine similarity of one query row against every row of `matrix`.

    cos(a, b) = (a . b) / (|a| |b|). Both sides are already L2 normalised, so this is one
    sparse dot product. Result: 1-D array with values in [0, 1].
    """
    scores = matrix @ query.T
    scores = scores.toarray() if hasattr(scores, "toarray") else np.asarray(scores)
    return np.clip(scores.ravel(), 0.0, 1.0)


def skill_coverage(skill_matrix, n_required, candidate_vector):
    """coverage = matched required skills / total required skills, for every job at once.

    Jobs with zero required skills get NaN (coverage is undefined, handled in scoring).
    """
    matched = np.asarray(skill_matrix @ candidate_vector).ravel()
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(n_required > 0, matched / np.maximum(n_required, 1), np.nan)


def top_k(scores, k):
    """Indices of the k highest scores, best first (argpartition avoids a full sort)."""
    k = min(k, len(scores))
    # Nothing was requested, so return an empty list
    if k <= 0:
        return np.array([], dtype=int)
    part = np.argpartition(-scores, k - 1)[:k]
    return part[np.argsort(-scores[part], kind="stable")]
