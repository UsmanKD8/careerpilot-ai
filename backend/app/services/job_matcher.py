"""Job index (fitted once, cached on disk) and the recommendation engine.

The index is rebuilt only when the dataset or the skill dictionary changes (hash check).
A request only transforms the resume with the already-fitted vectorizer.
"""
import hashlib
import re
import time

import joblib
import numpy as np
from scipy import sparse

from app.config import settings
from app.ml import clustering, scoring
from app.ml.semantic_matching import semantic
from app.ml.similarity import cosine_scores, skill_coverage, top_k
from app.ml.vectorizer import build_vectorizer, job_text
from app.services.job_filters import custom_metadata, dataset_mask, filter_rows
from app.services.skill_extractor import TOKEN, _key, get_extractor
from app.utils.dataset import load_jobs
from app.utils.exceptions import AppError, not_found

METHODS = ("tfidf", "hybrid", "semantic")


def skill_matrix_of(frame):
    """Sparse job x skill matrix (1 = the job requires the skill) and the skill names of its columns."""
    skill_names = sorted({s for required in frame.required for s in required})
    column = {name: i for i, name in enumerate(skill_names)}
    rows = [i for i, required in enumerate(frame.required) for _ in required]
    cols = [column[s] for required in frame.required for s in required]
    matrix = sparse.csr_matrix((np.ones(len(rows), dtype=np.float32), (rows, cols)),
                               shape=(len(frame), len(skill_names)))
    return skill_names, matrix


def build_parts(frame, seed=settings.random_seed, include_title=True, cluster=True, **vectorizer_overrides):
    """Fit everything that is expensive: TF-IDF, the job x skill matrix, SVD and K-Means."""
    texts = [job_text(t, d, r, include_title) for t, d, r in zip(frame.title, frame.description, frame.required)]
    vectorizer = build_vectorizer(len(frame), **vectorizer_overrides)
    tfidf = vectorizer.fit_transform(texts).tocsr()
    skill_names, skill_matrix = skill_matrix_of(frame)
    parts = {"vectorizer": vectorizer, "tfidf": tfidf, "skill_names": skill_names, "skill_matrix": skill_matrix}
    # Group similar jobs with K-Means
    if cluster:
        svd, reduced = clustering.reduce(tfidf, seed)
        model, k_report = clustering.choose_k(reduced, seed)
        parts.update(reduced=reduced, labels=model.labels_.astype(int), k_report=k_report,
                     clusters=clustering.describe_clusters(model, svd, vectorizer.get_feature_names_out(),
                                                           model.labels_, frame.category, skill_matrix, skill_names))
    return parts


SKILL_SMOOTHING = 10.0   # chosen with FEEDBACK_* on 16 tuning CVs, see scripts/tune_ranking.py
FEEDBACK_JOBS = 10
FEEDBACK_WEIGHT = 0.5


# Holds all jobs with their ready-made matching data
class JobIndex:
    # Prepare lookup tables for fast matching
    def __init__(self, frame, parts, dataset_hash):
        self.frame, self.hash = frame, dataset_hash
        self.filter_rows = filter_rows(frame)
        self.__dict__.update(parts)
        self.n_required = np.asarray(self.skill_matrix.sum(axis=1)).ravel()
        self.skill_col = {name: i for i, name in enumerate(self.skill_names)}
        # Rare skills say more about a job than common ones (inverse document frequency)
        demand = np.asarray(self.skill_matrix.sum(axis=0)).ravel()
        self.skill_idf = np.log((1 + len(frame)) / (1 + demand))
        self.required_idf = np.asarray(self.skill_matrix @ self.skill_idf).ravel()
        self.pos = {job_id: i for i, job_id in enumerate(frame.id)}

    # Find the row number of a job by its id
    def row(self, job_id):
        # Stop if the job does not exist
        if str(job_id) not in self.pos:
            raise not_found("Job")
        return self.pos[str(job_id)]

    # Turn the user's skills into a 0/1 vector
    def candidate_vector(self, skills):
        vector = np.zeros(len(self.skill_names), dtype=np.float32)
        for skill in skills:
            # Mark 1 for each skill the user has
            if skill in self.skill_col:
                vector[self.skill_col[skill]] = 1.0
        return vector

    def skill_weight(self, skill):
        """Weight of one skill; a skill that no posting lists counts as the rarest."""
        i = self.skill_col.get(skill)
        return float(np.log(1 + len(self.frame)) if i is None else self.skill_idf[i])

    def weighted_coverage(self, matched, required):
        """Share of the required skill weight that is matched. The smoothing constant stops a
        posting with a few common skills from reaching a high score."""
        if not required:
            return np.nan
        total = sum(map(self.skill_weight, required))
        return sum(map(self.skill_weight, matched)) / (total + SKILL_SMOOTHING)

    def text_query(self, text):
        """Query vector after pseudo-relevance feedback (the average of the most similar jobs is
        added to the CV), its score for every job, and the best score (used as the 100% mark)."""
        vector = self.vectorizer.transform([text])
        similarity = cosine_scores(vector, self.tfidf)
        k = min(FEEDBACK_JOBS, max(1, len(self.frame) // 100))
        dense = vector.toarray().ravel()
        if similarity.max() > 0:
            dense = dense + FEEDBACK_WEIGHT * np.asarray(self.tfidf[top_k(similarity, k)].mean(axis=0)).ravel()
            dense = dense / np.linalg.norm(dense)
        scores = np.clip(np.asarray(self.tfidf @ dense).ravel(), 0.0, 1.0)
        return dense, scores, max(float(scores.max()), 1e-9)

    # Short job texts for semantic matching
    def semantic_texts(self):
        return [f"{t}. {d[:1000]}" for t, d in zip(self.frame.title, self.frame.description)]


_index = None


# Create a fingerprint of the dataset and skill files
def index_hash():
    digest = hashlib.sha1(settings.jobs_csv.read_bytes())
    digest.update(settings.skills_json.read_bytes())
    return digest.hexdigest()[:16]


def get_index(force=False):
    """Load the cached index, or build and save it when the dataset changed."""
    global _index
    current = index_hash()
    # Load the index the first time or when the data changed
    if _index is None or _index.hash != current or force:
        frame = load_jobs(settings.jobs_csv)
        path = settings.artifacts_dir / f"index_{current}.joblib"
        # Use the saved index file if it exists
        if path.exists() and not force:
            parts = joblib.load(path)
        else:
            parts = build_parts(frame)
            settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
            for old in settings.artifacts_dir.glob("index_*.joblib"):
                old.unlink()
            joblib.dump(parts, path, compress=3)
        _index = JobIndex(frame, parts, current)
    return _index


# Get the skills from the resume plus any extra skills
def candidate_skills(text, extra=()):
    extractor = get_extractor()
    return list(dict.fromkeys([*extractor.names(text), *(extractor.canonical(s) for s in extra if s.strip())]))


def score_all(index, text, skills, method="hybrid", extra=()):
    """Score every job. Returns arrays on a 0-1 scale plus the method that was really used."""
    # Stop if the matching method is unknown
    if method not in METHODS:
        raise AppError(f"Unknown method. Choose one of: {', '.join(METHODS)}.", "INVALID_METHOD")
    full_text = f"{text} . {' '.join(extra)}" if extra else text
    similarity = cosine_scores(index.vectorizer.transform([full_text]), index.tfidf)
    coverage = skill_coverage(index.skill_matrix, index.n_required, index.candidate_vector(skills))
    used, note, sem = method, None, None
    skill = text_score = None
    # Get scores based on meaning
    if method == "semantic":
        sem = semantic.scores(full_text, index.hash)
        # Fall back to hybrid if the semantic model is missing
        if sem is None:
            used, note = "hybrid", f"Semantic model unavailable ({semantic.error}). Used skill-aware hybrid matching."
    # Use text similarity only
    if used == "tfidf":
        final, weights = similarity, {"tfidf": 1.0}
    # Combine the weighted skill score and the relative text score
    elif used == "hybrid":
        vector = index.candidate_vector(skills)
        skill = np.asarray(index.skill_matrix @ (vector * index.skill_idf)).ravel() / (index.required_idf + SKILL_SMOOTHING)
        skill = np.where(index.n_required > 0, skill, np.nan)
        _, feedback, best = index.text_query(full_text)
        text_score = feedback / best
        final = scoring.hybrid_score(skill, text_score, settings.w_skill, settings.w_tfidf)
        weights = {"skill_coverage": settings.w_skill, "tfidf": settings.w_tfidf}
    else:
        final = scoring.semantic_hybrid_score(sem, similarity, coverage, settings.w_sem,
                                              settings.w_sem_tfidf, settings.w_sem_skill)
        weights = {"semantic": settings.w_sem, "tfidf": settings.w_sem_tfidf, "skill_coverage": settings.w_sem_skill}
    return {"similarity": similarity, "coverage": coverage, "semantic": sem, "final": final,
            "skill": skill, "text": text_score,
            "method_used": used, "note": note, "weights": weights}


# Convert a 0-1 score to a percentage
def _pct(value):
    return round(float(value) * 100, 2)


def job_result(index, i, skills, scores, full=True):
    """One recommendation, with the numbers and a plain-language explanation."""
    row = index.frame.iloc[i]
    have = set(skills)
    matched = [s for s in row.required if s in have]
    missing = [s for s in row.required if s not in have]
    no_required = not row.required
    coverage = 0.0 if no_required else float(scores["coverage"][i])
    sim, final = float(scores["similarity"][i]), float(scores["final"][i])
    weights = scores["weights"]
    # Explain the TF-IDF score
    if scores["method_used"] == "tfidf":
        formula = f"Final = TF-IDF cosine similarity = {_pct(final)}%."
    # Explain the score of a job without listed skills
    elif no_required:
        formula = f"This posting lists no detectable skills, so the score uses the text score only = {_pct(final)}%."
    # Explain the hybrid score
    elif scores["method_used"] == "hybrid":
        formula = (f"Final = {weights['skill_coverage']:.2f} x {_pct(scores['skill'][i])} (skill score) + "
                   f"{weights['tfidf']:.2f} x {_pct(scores['text'][i])} (text score) = {_pct(final)}%.")
    else:
        formula = (f"Final = {weights['semantic']:.2f} x {_pct(scores['semantic'][i])} (semantic) + "
                   f"{weights['tfidf']:.2f} x {_pct(sim)} (TF-IDF) + "
                   f"{weights['skill_coverage']:.2f} x {_pct(coverage)} (skills) = {_pct(final)}%.")
    explanation = (f"Matched {len(matched)} of {len(row.required)} required skills"
                   f"{' (' + ', '.join(matched) + ')' if matched else ''}. "
                   f"{'Not detected in your resume: ' + ', '.join(missing) + '. ' if missing else ''}"
                   f"TF-IDF text similarity {_pct(sim)}%. {formula}")
    result = {"id": row.id, "title": row.title, "company": row.company, "location": row.location,
              "country": index.filter_rows[i]["country"], "category": row.category, "experience_level": row.experience_level,
              "employment_type": row.employment_type, "remote": row.remote,
              "required": list(row.required), "matched": matched, "missing": missing,
              "similarity_pct": _pct(sim), "coverage_pct": _pct(coverage), "match_pct": _pct(final),
              "cluster": int(index.labels[i]), "no_required_skills": no_required,
              "method": scores["method_used"], "explanation": explanation}
    # Add the two parts of the hybrid score
    if scores["text"] is not None:
        result["skill_pct"] = 0.0 if no_required else _pct(scores["skill"][i])
        result["text_pct"] = _pct(scores["text"][i])
    # Add the semantic score if it is available
    if scores["semantic"] is not None:
        result["semantic_pct"] = _pct(scores["semantic"][i])
    # Add the full job details
    if full:
        result.update(description=row.description, application_url=row.application_url,
                      salary_min=row.salary_min, salary_max=row.salary_max, currency=row.currency,
                      source=row.source)
    return result


# Mark which jobs pass the user's filters
def _filter_mask(index, filters):
    return dataset_mask(index, filters)


def shortlist(scores, allowed, pool):
    """Stage 1 of retrieve-then-re-rank: keep the `pool` jobs with the highest text similarity.

    Why: skill coverage alone cannot tell roles apart. A posting that lists three generic skills
    reaches 100% coverage for many resumes and would outrank every relevant job. Shortlisting by
    text similarity first removes those jobs; the final score of every job that is shown is still
    exactly the documented formula. For the semantic method the shortlist is the union of the
    TF-IDF and the embedding shortlists."""
    keep = np.zeros(len(allowed), dtype=bool)
    text = scores["similarity"] if scores.get("text") is None else scores["text"]
    for signal in (text, scores["semantic"]):
        # Keep the jobs with the highest score in this signal
        if signal is not None:
            keep[top_k(np.where(allowed, signal, -1.0), pool)] = True
    return keep & allowed


def score_custom(text, skills, roles, method="hybrid"):
    """Score jobs the user typed in (not in the dataset) with the same formula as dataset jobs.

    The fitted vectorizer is reused, so nothing is re-trained. A skill that is not in the
    dictionary is matched by a whole-word search in the resume text."""
    # No custom jobs to score
    if not roles:
        return []
    index, extractor, have = get_index(), get_extractor(), set(skills)
    resume = index.vectorizer.transform([text])
    query, _, best = index.text_query(text)
    results = []
    for role in roles:
        required, matched = [], []
        for raw in dict.fromkeys(s.strip() for s in role.skills if s.strip()):
            hit = extractor.forms.get(_key(TOKEN.findall(raw)))
            name = hit[0] if hit else raw
            # Skip a skill that was already added
            if any(previous.casefold() == name.casefold() for previous in required):
                continue
            found = name in have if hit else bool(re.search(rf"(?<!\w){re.escape(raw)}(?!\w)", text, re.I))
            required.append(name)
            matched += [name] if found else []
        vector = index.vectorizer.transform([job_text(role.title, role.description, required)])
        sim = float(resume.multiply(vector).sum())            # both rows are L2-normalised: dot = cosine
        coverage = len(matched) / len(required) if required else np.nan
        # ponytail: custom jobs have no cached embedding, so "semantic" falls back to the hybrid formula here.
        used = "tfidf" if method == "tfidf" else "hybrid"
        skill = index.weighted_coverage(matched, required)
        text_score = min(1.0, float((vector @ query)[0]) / best)
        final = sim if used == "tfidf" else float(scoring.hybrid_score([skill], [text_score], settings.w_skill, settings.w_tfidf)[0])
        # ponytail: cluster = cluster of the most similar dataset job (no SVD/K-Means transform kept in the index).
        nearest = int((index.tfidf @ vector.T).toarray().ravel().argmax())
        results.append({"id": role.id, "title": role.title, "company": role.company or None,
                        "location": role.location or None, "description": role.description, **custom_metadata(role),
                        "required": required, "matched": matched, "missing": [s for s in required if s not in matched],
                        "similarity_pct": _pct(sim), "coverage_pct": _pct(0.0 if not required else coverage),
                        "skill_pct": _pct(skill) if required else 0.0, "text_pct": _pct(text_score),
                        "match_pct": _pct(final), "cluster": int(index.labels[nearest]),
                        "no_required_skills": not required, "method": used, "custom": True,
                        "explanation": f"{'Saved public listing' if role.source and role.source != 'custom' else 'Your own job'}. Matched {len(matched)} of {len(required)} detected/listed skills. "
                                       f"TF-IDF text similarity {_pct(sim)}%. Final = {_pct(final)}%."})
    return results


def recommend(text, method="hybrid", top_n=25, extra_skills=(), filters=None, skills=None, include_ids=()):
    """Rank jobs for a resume. `skills` overrides extraction (used when the frontend edits skills).
    `include_ids` are returned even when they are outside the top N (bookmarked / tracked jobs)."""
    # Stop if the resume is empty
    if not text or not text.strip():
        raise AppError("Enter resume text first.", "EMPTY_TEXT")
    started = time.perf_counter()
    index = get_index()
    # Skills edited by the user replace the CV text, otherwise the old text would still decide the ranking
    if skills:
        text = ". ".join(skills)
    skills = candidate_skills(text, extra_skills) if skills is None else candidate_skills("", [*skills, *extra_skills])
    scores = score_all(index, text, skills, method, extra_skills)
    eligible = _filter_mask(index, filters)
    allowed = eligible.copy()
    candidate_jobs = int(eligible.sum())
    strategy = "All jobs are ranked by the final match."
    pool = settings.candidate_pool if scores["method_used"] == "hybrid" else settings.semantic_pool
    # Shortlist the most similar jobs before the final ranking
    if scores["method_used"] != "tfidf" and 0 < pool < allowed.sum() and scores["similarity"].max() > 0:
        allowed = shortlist(scores, allowed, pool)
        strategy = (f"Two stages: the {pool} most text-similar jobs are shortlisted, "
                    "then ordered by the final match formula.")
    ranking = np.where(allowed, scores["final"], -1.0)
    order = [i for i in top_k(ranking, top_n) if ranking[i] >= 0]
    recommended = set(order)
    order += [index.pos[j] for j in dict.fromkeys(map(str, include_ids)) if j in index.pos and index.pos[j] not in recommended]
    jobs = [dict(job_result(index, i, skills, scores),
                 matches_filters=bool(eligible[i]), is_recommendation=i in recommended)
            for i in order]
    return {"method_requested": method, "method_used": scores["method_used"], "note": scores["note"],
            "weights": scores["weights"], "ranking_strategy": strategy, "skills": sorted(skills, key=str.lower),
            "total_jobs": len(index.frame), "candidate_jobs": candidate_jobs,
            "jobs": jobs,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1)}


def compare_methods(text, top_n=10, filters=None):
    """Compare algorithms under identical catalog filters, including small/empty candidate sets."""
    runs = {method: recommend(text, method, top_n, filters=filters) for method in METHODS}
    ids = {method: [job["id"] for job in run["jobs"]] for method, run in runs.items()}
    pairs = (("tfidf", "hybrid"), ("tfidf", "semantic"), ("hybrid", "semantic"))
    overlap = {f"{a}_vs_{b}": len(set(ids[a]) & set(ids[b])) for a, b in pairs}
    denominators = {f"{a}_vs_{b}": min(len(ids[a]), len(ids[b])) for a, b in pairs}
    return {"top_n": top_n, "methods": runs, "overlap_in_top_n": overlap,
            "overlap_denominators": denominators}


def simulate(text, job_id, add_skills, method="hybrid"):
    """What-if: recompute the match for one job as if the candidate had extra skills.
    Nothing is stored and the resume text is never modified."""
    index = get_index()
    i = index.row(job_id)
    current = candidate_skills(text)
    extractor = get_extractor()
    added = [s for s in dict.fromkeys(extractor.canonical(a) for a in add_skills if a.strip()) if s not in current]

    # Score the job with some extra skills added
    def run(extra):
        return job_result(index, i, [*current, *extra], score_all(index, text, [*current, *extra], method, extra), full=False)

    before, after = run([]), run(added)
    per_skill = []
    for skill in added:
        one = run([skill])
        per_skill.append({"skill": skill, "simulated_match_pct": one["match_pct"],
                          "improvement_points": round(one["match_pct"] - before["match_pct"], 2),
                          "required_by_job": skill in before["required"]})
    return {"job_id": before["id"], "job_title": before["title"], "method_used": before["method"],
            "added_skills": added,
            "original_match_pct": before["match_pct"], "simulated_match_pct": after["match_pct"],
            "improvement_points": round(after["match_pct"] - before["match_pct"], 2),
            "original_coverage_pct": before["coverage_pct"], "simulated_coverage_pct": after["coverage_pct"],
            "original_similarity_pct": before["similarity_pct"], "simulated_similarity_pct": after["similarity_pct"],
            "original_missing_skills": before["missing"], "remaining_missing_skills": after["missing"],
            "newly_matched_skills": [s for s in after["matched"] if s not in before["matched"]],
            "per_skill": sorted(per_skill, key=lambda r: -r["improvement_points"]),
            "disclaimer": "A simulation of the matching score only. Learning a skill does not guarantee a job."}


def similar_jobs(job_id, top_n=10):
    """Nearest jobs in the LSA space plus the cluster summary (alternative career paths)."""
    index = get_index()
    i = index.row(job_id)
    scores = index.reduced @ index.reduced[i]
    scores[i] = -1.0
    frame = index.frame
    similar = [{"id": frame.id[j], "title": frame.title[j], "company": frame.company[j],
                "location": frame.location[j], "category": frame.category[j],
                "similarity_pct": _pct(max(0.0, scores[j])), "cluster": int(index.labels[j]),
                "same_cluster": bool(index.labels[j] == index.labels[i])} for j in top_k(scores, top_n)]
    cluster = index.clusters[int(index.labels[i])]
    related = [c["category"] for c in cluster["categories"] if c["category"] != frame.category[i]]
    return {"job_id": frame.id[i], "title": frame.title[i], "category": frame.category[i],
            "cluster": cluster, "related_categories": related, "similar": similar}
