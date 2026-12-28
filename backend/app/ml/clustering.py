"""Unsupervised job clustering: TF-IDF -> TruncatedSVD (LSA) -> K-Means.

K-Means minimises the within-cluster sum of squares
    J = sum_k sum_{x in C_k} ||x - mu_k||^2
k is not hard-coded: we try several values and keep the one with the best silhouette
score among those that do not produce tiny clusters. Inertia per k is kept for the elbow plot.
"""
import numpy as np
from sklearn.cluster import KMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import normalize
from threadpoolctl import threadpool_limits


def reduce(matrix, seed, n_components=100):
    """LSA: project the sparse TF-IDF matrix to a small dense space, then L2 normalise
    (so Euclidean K-Means behaves like cosine K-Means)."""
    n = max(2, min(n_components, matrix.shape[0] - 1, matrix.shape[1] - 1))
    svd = TruncatedSVD(n_components=n, random_state=seed)
    return svd, normalize(svd.fit_transform(matrix)).astype(np.float32)


# Return the cluster counts (k) to try
def candidate_ks(n_docs):
    # Use small k values for a small dataset
    if n_docs < 200:
        return [k for k in range(3, 11) if k < n_docs]
    return [6, 8, 10, 12, 15, 18, 21, 24, 30]


def choose_k(reduced, seed, candidates=None):
    """Fit K-Means for each candidate k. Returns (best_k, labels, report rows)."""
    n = len(reduced)
    rows, fits = [], {}
    with threadpool_limits(limits=1):
        for k in candidates or candidate_ks(n):
            model = KMeans(n_clusters=k, random_state=seed, n_init=5).fit(reduced)
            sizes = np.bincount(model.labels_, minlength=k)
            silhouette = silhouette_score(reduced, model.labels_, sample_size=min(3000, n), random_state=seed)
            rows.append({"k": k, "inertia": float(model.inertia_), "silhouette": float(silhouette),
                         "min_cluster_size": int(sizes.min()), "max_cluster_size": int(sizes.max())})
            fits[k] = model
    min_size = max(2, int(0.005 * n))
    eligible = [r for r in rows if r["min_cluster_size"] >= min_size] or rows
    best = max(eligible, key=lambda r: r["silhouette"])["k"]
    for r in rows:
        r["selected"] = r["k"] == best
    return fits[best], rows


def describe_clusters(model, svd, feature_names, labels, categories, skill_matrix, skill_names, top=8):
    """Human-readable summary per cluster: keywords, main job categories, common skills."""
    centroid_terms = svd.inverse_transform(model.cluster_centers_)
    info = []
    for k in range(model.n_clusters):
        members = np.flatnonzero(labels == k)
        keywords = [feature_names[i].replace("_", " ") for i in np.argsort(-centroid_terms[k])[:top]]
        cats, counts = np.unique(np.asarray(categories, dtype=object)[members].astype(str), return_counts=True)
        order = np.argsort(-counts)[:5]
        skill_counts = np.asarray(skill_matrix[members].sum(axis=0)).ravel()
        common = [{"skill": skill_names[i], "share": round(float(skill_counts[i]) / len(members), 3)}
                  for i in np.argsort(-skill_counts)[:top] if skill_counts[i] > 0]
        named = [i for i in order if cats[i] != "Other" and counts[i] >= 0.2 * len(members)]
        label = (cats[named[0]] + ": " if named else "") + ", ".join(keywords[:3])
        info.append({"cluster": k, "size": int(len(members)), "label": label,
                     "keywords": keywords,
                     "categories": [{"category": cats[i], "count": int(counts[i])} for i in order],
                     "common_skills": common})
    return info
