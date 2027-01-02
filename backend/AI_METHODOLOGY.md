# CareerPilot AI: AI methodology

> **Update, 2 January 2027.** The hybrid formula in section 9 (0.60 x coverage + 0.40 x cosine) was replaced. The new one is 0.40 x skill score (rare skills weigh more, smoothing 10) + 0.60 x text score (pseudo-relevance feedback from 10 jobs, relative to the best job), with a shortlist of 50. It was chosen on 16 tuning CVs and measured once on 24 other CVs: NDCG@10 0.636, against 0.406 for the old formula and 0.646 for TF-IDF. Reproduce with `python scripts/tune_ranking.py`. Sections 9 to 13 describe the older version.

Every number in this document was measured by the scripts in this repository on the development laptop (CPU only). To reproduce: `python scripts\evaluate_models.py` and `python scripts\benchmark.py`. Full tables: `artifacts/evaluation/report.md`, `artifacts/benchmark.json`.

## 1. Problem statement

Students write resumes without knowing which skills employers ask for, and they search job boards by title only. They need three answers: *How complete is my resume? Which jobs fit my skills? What should I learn next?* CareerPilot AI answers these with classical, explainable machine learning that runs offline on a normal laptop.

## 2. Objectives

1. Read a resume (PDF, DOCX, TXT or form data) and extract structured information without inventing anything.
2. Detect skills with a transparent dictionary method, including aliases and negation.
3. Score resume completeness with a fixed, visible checklist.
4. Recommend jobs from a real public dataset and explain every score.
5. Group similar jobs with unsupervised learning.
6. Show the skill gap for a job, simulate "what if I learn X", and build an ordered learning roadmap.
7. Measure the methods honestly and report limitations.

Not objectives: predicting hiring decisions, guaranteeing ATS compatibility, or replacing a career adviser.

## 3. System architecture

```
React frontend (separate)  ──REST/JSON──►  FastAPI (app/main.py, app/api/routes)
                                               │
                         ┌─────────────────────┼──────────────────────┐
                         ▼                     ▼                      ▼
                 services/ (logic)        ml/ (maths)          SQLite via SQLAlchemy
   resume_parser, skill_extractor,   preprocessing, vectorizer,   resumes, analyses, jobs,
   resume_analyzer, job_matcher,     similarity, scoring,         saved jobs, applications,
   skill_gap, roadmap_generator,     clustering, semantic,        roadmaps, cover letters
   cover_letter, analytics           evaluation
                         │
                         ▼
   artifacts/  cached index (TF-IDF matrix, skill matrix, SVD, K-Means), optional embeddings
```

Offline phase (`scripts/prepare_dataset.py`, `scripts/build_index.py`): clean the dataset, fit the models, cache them with joblib. Online phase: a request only transforms one resume and does sparse matrix products, which is why a full analysis takes about 42 ms on 8,020 jobs. The cache key is a hash of the jobs file and the skill dictionary, so the index rebuilds itself when either changes.

## 4. Dataset

| | |
|---|---|
| Source | Hugging Face `xanderios/linkedin-job-postings`, file `job_postings.csv` (MIT licence per the dataset card) |
| Raw size | 33,246 LinkedIn postings, listed August to November 2023, mostly United States |
| Used | 8,020 postings, 27 categories |
| Obtained by | downloading the published file; this project scraped nothing |

Known gaps in the source, kept as empty values and never filled in: company name (the file has only a numeric id, so 100% empty), salary (about 62% empty). The data is from 2023 and from one site, so it is a teaching corpus, not a live job market.

A second, tiny corpus (`data/samples/jobs_sample.csv`, 24 **fictional** jobs) is used for tests and as the fallback when the real file is absent.

## 5. Data preprocessing

`scripts/prepare_dataset.py`, with pandas:

| Step | Rows left |
|---|---|
| Raw file | 33,246 |
| Title and description present | 33,245 |
| HTML and broken characters removed, descriptions under 200 characters dropped | 33,102 |
| Duplicates removed (same id, or same title + description) | 30,325 |
| Skills extracted, at least 3 detected skills kept | 8,020 |

Then: category from ordered regular-expression rules on the title (26 categories + Other); experience level, employment type, location and remote flag normalised to fixed vocabularies; salary kept as given.

Why "at least 3 skills": with one or two generic skills (for example *Communication*), almost any resume reaches 100% coverage, which made the first recommendations meaningless. The threshold was set after seeing that failure, before any evaluation was run.

Text for the vectorizer: lower-case, tokenise with a regex that keeps `c++`, `c#`, `.net`, `node.js`, remove English stop words. Detected skills are also appended as single tokens (`power_bi`, `machine_learning`) so a multi-word skill counts as one term. We do not stem or lemmatise: it keeps the vocabulary readable and avoids a dependency. Its effect on ranking was not measured.

## 6. NLP pipeline

**Resume parsing** (`resume_parser.py`). pypdf / python-docx / plain decoding → Unicode normalisation → section detection by heading keywords → regex extraction of email, phone and links → per-section parsers for education, experience and projects. A missing field is returned as `null` and listed under `missing_information`. Empty, corrupted, password-protected and image-only files produce a specific error code. Scanned PDFs need OCR, which is outside this project.

**Skill extraction** (`skill_extractor.py`). Rule-based, dictionary of 434 skills in 22 categories with aliases (`data/skills/skills.json`):

1. Tokenise, keeping symbols that matter (`C++`, `C#`, `.NET`).
2. Look up n-grams longest first, so "Power BI" wins over "Power".
3. Map aliases to one canonical name (`sklearn` → `Scikit-learn`, `JS` → `JavaScript`).
4. Ambiguous short forms are case-sensitive (`R`, `C`, `Go`, `Excel` as a verb in "excel at").
5. Negation: a skill inside a clause such as "no experience with Docker" is reported separately under `negated` and not counted.
6. Emails and URLs are removed first, so `github.com/...` does not count as the skill GitHub.
7. Each skill is returned with its category and the sentence it was found in (evidence).

Why rules and not a trained NER model: there is no labelled training data, the output must be explainable in a viva, and the result must be deterministic. The cost is recall: a skill that is not in the dictionary is not found.

**Resume quality score** (`resume_analyzer.py`). A deterministic checklist, 100 points: contact 10, summary 10, education 10, technical skills 20, experience **or** projects 20 (so students without jobs are not punished), quantified results 10, action verbs 10, structure 10. It measures completeness. It is labelled a heuristic and says nothing about hiring chances or ATS behaviour.

## 7. TF-IDF

For term $t$ in document $d$, with $N$ documents and $df(t)$ documents containing $t$ (scikit-learn's smoothed form with sublinear term frequency):

$$tf(t,d)=1+\ln(\text{count}(t,d))\qquad idf(t)=\ln\frac{1+N}{1+df(t)}+1\qquad w(t,d)=tf(t,d)\cdot idf(t)$$

Each document vector is then divided by its Euclidean length (L2 normalisation).

Settings: unigrams and bigrams, `min_df=2`, `max_df=0.8`, at most 50,000 terms. The vectorizer is fitted on job postings only; a resume is transformed with the fitted vocabulary. Result on the real corpus: a sparse matrix of 8,020 × 50,000 with 2,581,965 non-zero values. Notebook 04 recomputes these weights by hand and matches scikit-learn.

## 8. Cosine similarity

$$\cos(A,B)=\frac{A\cdot B}{\lVert A\rVert\,\lVert B\rVert}$$

It measures the angle between two vectors, so a long posting and a short resume can still be similar. Because all vectors are L2-normalised, the cosine is just the dot product, and all 8,020 similarities come from one sparse matrix-vector product. With non-negative TF-IDF weights the value is between 0 and 1.

## 9. Hybrid recommendation

$$\text{Skill coverage}=\frac{|\text{resume skills}\cap\text{required skills}|}{|\text{required skills}|}$$

$$\text{Final match}=0.60\times\text{Skill coverage}+0.40\times\text{Cosine similarity}$$

Example (automated test): candidate has Python, Excel, Power BI; Data Analyst requires Python, SQL, Excel, Power BI. Coverage = 3/4 = 75%. Add SQL: 4/4 = 100%, and the final score is recalculated by the same formula. Nothing is hard-coded.

Details:

- Weights are configuration (`W_SKILL`, `W_TFIDF`), default 0.60 / 0.40 as specified.
- A job with no listed skills has undefined coverage; it is scored by text similarity alone and flagged.
- **Two-stage ranking.** For `hybrid` and `semantic` on a large corpus, the 200 most text-similar jobs are shortlisted first and only those are ranked by the formula (`CANDIDATE_POOL`). Reason: in the evaluation, scoring all jobs let unrelated postings with a few easy skills reach the top. The formula and the percentages shown per job are identical in both strategies. 200 was fixed in advance and not tuned.
- Every result carries matched skills, missing skills, both component percentages and a sentence with the arithmetic.

**Optional semantic method** (experimental): `0.40 × sentence-embedding cosine (all-MiniLM-L6-v2) + 0.25 × TF-IDF cosine + 0.35 × skill coverage`. Embeddings for all jobs are computed once (141 s on this CPU) and cached. If the package, model or cache is missing, the API falls back to the hybrid method and says so.

## 10. K-Means clustering

Pipeline: TF-IDF matrix → TruncatedSVD to 100 dimensions (latent semantic analysis; K-Means works poorly on 50,000 sparse dimensions) → L2 normalisation → K-Means with `random_state=42`.

K-Means minimises the within-cluster sum of squares (inertia):

$$J=\sum_{k=1}^{K}\sum_{x\in C_k}\lVert x-\mu_k\rVert^2$$

Choosing $k$: for each candidate we record inertia (elbow plot) and the silhouette score

$$s(i)=\frac{b(i)-a(i)}{\max(a(i),b(i))}$$

where $a$ is the mean distance to the point's own cluster and $b$ to the nearest other cluster. We take the $k$ with the best silhouette among candidates whose smallest cluster holds at least 0.5% of the jobs.

| k | 6 | 8 | 10 | 12 | 15 | 18 | 21 | 24 | 30 |
|---|---|---|---|---|---|---|---|---|---|
| Silhouette | 0.0556 | 0.0556 | 0.0585 | 0.0576 | 0.0630 | 0.0659 | 0.0671 | 0.0776 | **0.0840** |

Selected $k=30$; cluster sizes min / median / max = 60 / 232 / 735. The silhouette is low in absolute terms and still rising at the largest candidate, which means job postings overlap heavily and there is no natural number of groups. The clusters are used only to label related roles and to suggest similar jobs. They are not ground truth. Each cluster is described by its top TF-IDF terms, most common skills and dominant categories.

## 11. Skill gap methodology

For a chosen job: `missing = required − resume skills`, `matched = required ∩ resume skills`.

To order what to learn first, the skills missing across the top $N$ recommended jobs (default 25) each get a priority:

$$\text{priority}=0.5\times\text{frequency}+0.3\times\text{role relevance}+0.2\times\text{score gain}$$

- *frequency*: share of those $N$ jobs that require the skill;
- *role relevance*: share of all postings in the target category that require it;
- *score gain*: average rise in match points if the skill is learned (skill weight × 100 ÷ number of required skills of the job), divided by the largest gain so it is on a 0–1 scale.

These three weights are a design choice, not a learned model. The dataset has no "required vs preferred" flag, so that factor is not used.

**What-if simulator**: re-runs the same scoring engine with hypothetical skills added and returns old score, new score and the difference, in total and per skill. It does not change the stored resume.

**Roadmap**: missing skills relevant to the role, plus their prerequisites from a hand-written dependency graph, sorted topologically (Kahn's algorithm) so that, for example, Python comes before Pandas. Effort hours are rough estimates per skill category. No learning URLs are generated, because we cannot verify them. Learning a skill does not guarantee a job, and the output says so.

## 12. Evaluation methodology

**Test queries.** 8 synthetic resumes (AI student, data analyst, ML engineer, frontend, backend, experienced engineer, fresh graduate, career changer) in `data/samples/eval/eval_set.json`.

**Relevance labels**, written before any metric was computed:

- *Experiment A, sample corpus (24 jobs).* A graded label (2 = target role, 1 = related, 0 = not relevant) for each resume–job pair.
- *Experiment B, real corpus (8,020 jobs).* A job is relevant if its category is a target (2) or related (1) category for the resume. The category comes from the job **title**, so the title is removed from the matching text in this experiment to avoid leakage.

**Metrics** (`app/ml/evaluation.py`, unit-tested):

- Precision@k: share of the top $k$ that is relevant. Recall@k: share of all relevant jobs found in the top $k$.
- MRR: mean of $1/\text{rank}$ of the first relevant job.
- $\text{DCG@k}=\sum_{i=1}^{k}\frac{2^{rel_i}-1}{\log_2(i+1)}$, and NDCG@k = DCG@k divided by the best possible DCG@k.
- Skill extraction: precision, recall, F1 against 32 hand-labelled sentences (97 skills).

**Methods compared**: keyword overlap (Jaccard) as a baseline, TF-IDF + cosine, skill coverage only, hybrid (all jobs scored), hybrid (shortlist + re-rank, the app default), semantic hybrid (both strategies).

**What this evaluation cannot show.** The resumes are synthetic and the labels were written by the AI coding assistant that built the system, not by recruiters or students. Eight queries are too few for statistical significance. Category labels are a proxy: a "Data Analyst" posting is counted as relevant for a data analyst resume whatever its seniority or domain. No real hiring outcomes were used. The numbers support comparing methods with each other, nothing more.

## 13. Experimental results

### Ranking

**A. Sample corpus (24 fictional jobs)**

| Method | P@5 | P@10 | MRR | NDCG@10 |
|---|---|---|---|---|
| Keyword overlap | 0.650 | 0.438 | 1.000 | 0.914 |
| TF-IDF + cosine | 0.650 | 0.462 | 1.000 | 0.930 |
| Skill coverage only | 0.675 | 0.425 | 1.000 | 0.921 |
| Hybrid 0.60/0.40 | 0.725 | 0.450 | 1.000 | 0.940 |
| Semantic hybrid | 0.775 | 0.487 | 1.000 | 0.965 |

**B. Real corpus (8,020 postings, title removed)**

| Method | P@5 | P@10 | MRR | NDCG@10 |
|---|---|---|---|---|
| Keyword overlap | 0.750 | 0.662 | 1.000 | 0.528 |
| **TF-IDF + cosine** | **0.800** | **0.825** | 0.938 | **0.655** |
| Skill coverage only | 0.500 | 0.388 | 0.575 | 0.306 |
| Hybrid, all jobs scored | 0.500 | 0.475 | 0.625 | 0.363 |
| Hybrid, shortlist + re-rank (app default) | 0.600 | 0.538 | 0.635 | 0.414 |
| Semantic hybrid, all jobs scored | 0.750 | 0.662 | 0.792 | 0.538 |
| Semantic hybrid, shortlist + re-rank | 0.750 | 0.662 | 0.792 | 0.551 |

Recall@k is below 0.02 for every method in B because each resume has 221 to 1,539 relevant jobs; it is not informative there.

**What the results say.**

1. On the small sample the methods order as expected: hybrid above TF-IDF, semantic hybrid on top. The differences are a few jobs across 8 queries.
2. On real data the order changes: **plain TF-IDF ranks best, and the specified 0.60/0.40 hybrid ranks clearly worse.** Skill coverage alone is the weakest method (0.306). Real postings often list few and generic skills, so many unrelated jobs reach high coverage, and with weight 0.60 that outweighs text similarity, whose values are numerically small.
3. Shortlisting before re-ranking helps the hybrid (0.363 → 0.414) but does not close the gap.
4. The semantic method recovers most of the loss (0.551) because the embedding term is a second topical signal.
5. Hardest query: the career changer (accounting to data), hybrid NDCG@10 = 0.121. The resume text is about accounting while the target is data roles; no text-similarity method can see intent.

**Weight sweep** (hybrid, real corpus, NDCG@10):

| Skill weight | 0.0 | 0.2 | 0.4 | 0.6 | 0.8 | 1.0 |
|---|---|---|---|---|---|---|
| all jobs scored | 0.655 | 0.510 | 0.406 | 0.363 | 0.337 | 0.306 |
| shortlist + re-rank | 0.655 | 0.537 | 0.439 | 0.414 | 0.407 | 0.400 |

**Shortlist size** (hybrid 0.60/0.40, NDCG@10): all 0.363, 1000 → 0.363, 500 → 0.396, 200 → 0.414, 100 → 0.502, 50 → 0.555.

Both tables point the same way: on this test set, less weight on coverage and a smaller shortlist score higher. We **did not** change the defaults to chase these numbers. With 8 synthetic queries and proxy labels that would be fitting to the test set. The app keeps the specified 0.60/0.40 and a shortlist of 200, both configurable, and offers `method: "tfidf"` and the comparison endpoint so the difference can be shown live.

**Why keep the hybrid as the default at all?** The product needs more than a ranked list. Coverage gives each recommendation a reason (matched and missing skills) and drives the skill gap, simulator and roadmap. The evaluation measures only topical ranking by category, not whether the candidate has the skills for the job, which is the thing coverage adds.

**TF-IDF parameter study** (TF-IDF + cosine, real corpus, NDCG@10): used setting 0.655; unigrams only 0.675; no sublinear tf 0.674; `min_df=1` 0.649; `min_df=5` 0.651; `max_df=1.0` 0.655; 10k vocabulary 0.640. All within 0.035 of each other, which at this sample size is noise; the setting was not changed.

### Skill extraction

32 sentences, 97 gold skills: TP = 80, FP = 1, FN = 17.

| Average | Precision | Recall | F1 |
|---|---|---|---|
| micro | 0.988 | 0.825 | 0.899 |
| macro | 0.922 | 0.846 | 0.874 |

What it reports is nearly always right; what it misses are (a) skills implied but not named ("MERN stack", "leads teams" → Leadership), (b) dictionary gaps (Jest, Prototyping), (c) the single-letter skill R at the start of a sentence. The one false positive is the verb in "Excel at problem solving" at the start of a sentence, where capitalisation cannot separate verb from product. The extractor was not adjusted after seeing these errors, so the figures are not inflated by fixing the test cases.

### Clustering

k = 30, silhouette 0.0840 (see section 10).

### Performance (8,020 jobs, laptop CPU)

| Measurement | Result |
|---|---|
| Classical index build (TF-IDF, SVD, K-Means) | about 17 s, once |
| App startup with cached index | about 1 s (2.3 s including first database seed) |
| PDF text extraction (1 page, median) | 3.8 ms |
| Resume parsing / quality scoring | 1.0 ms / 1.3 ms |
| Recommendation, TF-IDF / hybrid | 40.6 ms / 40.3 ms |
| Full analysis (`/api/analyze`) | 41.8 ms |
| Semantic model load (first semantic request) | 13.6 s |
| Semantic recommendation after load | 82.1 ms |
| Memory: classical only / with semantic model | 295 MB / 698 MB |
| Index file / processed dataset | 16.8 MB / 31.4 MB |

### Software tests

`python -m pytest`: 72 tests passed (skill extraction, parsing and error cases, ML maths, API contract, full workflow including the 75% → 100% scenario).

## 14. Limitations

1. **Evaluation**: 8 synthetic resumes, labels by an AI assistant, category proxy on real data, no statistical significance, no human validation.
2. **The default hybrid ranks worse than plain TF-IDF on the real corpus** (section 13). It is kept for explainability, and this is stated openly.
3. **Dictionary method**: unknown skills are invisible; no proficiency level; a skill is "present" after one mention; negation handling is clause-level and simple.
4. **Required skills are extracted from posting text**, so "nice to have" skills count as required.
5. **Dataset**: 2023, one site, mostly US, no company names, salary mostly missing. Not a live job market.
6. **Categories** come from title rules; 27 buckets with a large "Other".
7. **Clusters** overlap (silhouette 0.08); they are an exploration aid.
8. **Resume parsing** is heuristic: unusual layouts, tables, two-column PDFs and scans can be read wrongly. English only.
9. **Resume score** measures checklist completeness, not quality of experience.
10. **Semantic model** needs a one-time download and about 400 MB more memory; it is optional.
11. **Generative writing** (Gemini) was tested with a mocked API only, not with a real key. The offline template writer is the tested path.
12. Single-user demo: no login, no multi-user data separation.

## 15. Future improvements

1. A human-labelled evaluation set (for example 50 resumes rated by students and one recruiter), then tune weights with cross-validation.
2. Distinguish required from preferred skills in postings, and weight skills by rarity (an IDF-weighted coverage) so generic skills count less.
3. Learn the combination with a learning-to-rank model once real click or rating data exists.
4. Skill proficiency and recency from experience dates.
5. Skill extraction with a trained NER model, with the dictionary as a fallback.
6. A newer and local (Pakistan) job dataset with a clear licence.
7. OCR for scanned resumes; multilingual support.
8. Approximate nearest-neighbour search if the corpus grows beyond a few hundred thousand jobs.
