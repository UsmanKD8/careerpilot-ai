"""Create the 8 teaching notebooks and execute them so they contain real outputs.

    pip install -r requirements-optional.txt      (nbformat, nbclient, ipykernel)
    python scripts/evaluate_models.py             (notebook 08 reads its results)
    python scripts/build_notebooks.py

The notebooks import the backend modules, so they always show what the app really does.
You can also open them in Jupyter / VS Code and run them cell by cell.
"""
import sys
from pathlib import Path

import nbformat
from nbclient import NotebookClient

OUT = Path(__file__).resolve().parent.parent / "notebooks"
SETUP = """import sys, json, warnings
sys.path.insert(0, "..")
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, matplotlib.pyplot as plt
from app.config import settings
pd.set_option("display.max_colwidth", 90)
plt.rcParams["figure.figsize"] = (8, 3.5)"""
STUDENT = 'resume = (settings.data_dir / "samples" / "sample_resume_student.txt").read_text(encoding="utf-8")'

NOTEBOOKS = {
"01_data_exploration": [
("md", "# 1. Data exploration\n\n**Goal:** understand the job dataset before any modelling.\n\n"
       "The raw data is a public LinkedIn job-postings CSV (Hugging Face `xanderios/linkedin-job-postings`, MIT licence). "
       "`scripts/prepare_dataset.py` cleans it with **Pandas** into `data/processed/jobs.csv`. "
       "If that file does not exist the app uses the small fictional sample in `data/samples/jobs_sample.csv`."),
("code", SETUP + "\njobs = pd.read_csv(settings.jobs_csv)\nprint('file:', settings.jobs_csv.name, '| rows:', len(jobs), '| columns:', len(jobs.columns))\njobs.head(3)"),
("md", "## Cleaning steps and how many rows each step kept\n\nMissing values → HTML cleaning → short descriptions removed → duplicates removed → skill extraction → keep postings with at least 3 detected skills."),
("code", "report_file = settings.jobs_csv.with_name('dataset_report.json')\nreport = json.loads(report_file.read_text()) if report_file.exists() else {}\npd.Series(report.get('steps', {'rows': len(jobs)}), name='rows').to_frame()"),
("md", "## Missing values\n\nUnavailable fields stay empty (null). We never invent a company or a salary."),
("code", "(jobs.isna().mean() * 100).round(1).rename('% missing').to_frame().T"),
("md", "## Job categories\n\nThe category is derived from the job title with ordered keyword rules (`app/utils/dataset.py`)."),
("code", "counts = jobs['category'].fillna('Other').value_counts() if 'category' in jobs else pd.Series(dtype=int)\nax = counts.sort_values().plot.barh(figsize=(8, 7), color='teal')\nax.set(title='Jobs per category', xlabel='number of postings'); plt.tight_layout(); plt.show()"),
("code", "skills = jobs['skills'].str.split('|')\nper_job = skills.str.len()\nfig, (a, b) = plt.subplots(1, 2, figsize=(12, 3.8))\nper_job.clip(upper=25).plot.hist(bins=23, ax=a, color='navy'); a.set(title='Detected skills per job', xlabel='skills')\nskills.explode().value_counts().head(20).sort_values().plot.barh(ax=b, color='teal'); b.set(title='20 most requested skills')\nplt.tight_layout(); plt.show()\nprint('mean skills per job:', round(per_job.mean(), 2), '| median:', per_job.median())"),
("md", "## Conclusion\n\n- The table and charts above describe the dataset the model is fitted on; they are recomputed every time this notebook runs.\n"
       "- Several columns are mostly empty (see the missing-value row). The API returns them as `null`.\n"
       "- A few skills appear in a large share of postings. TF-IDF handles this later by giving common terms a low weight."),
],
"02_text_preprocessing": [
("md", "# 2. Text preprocessing\n\n**Goal:** turn messy text into clean tokens that a model can count.\n\n"
       "Pipeline (`app/ml/preprocessing.py`):\n\n1. remove HTML tags and entities\n2. remove personal identifiers (email, phone, links)\n"
       "3. lowercase and tokenize, **keeping technical punctuation** (`C++`, `C#`, `.NET`, `Node.js`)\n"
       "4. collapse every skill phrase or alias into one token (`ML`, `machine learning` → `machine_learning`)\n5. remove stopwords and pure numbers\n\n"
       "Lemmatization is not applied: skills are already normalised by the dictionary, and bigrams + sublinear TF worked well enough."),
("code", SETUP + "\nfrom app.ml.preprocessing import clean_html, tokenize, STOPWORDS\nfrom app.services.skill_extractor import strip_identifiers, get_extractor"),
("code", "raw = '<p>Senior <b>ML</b> Engineer &amp; Node.js / C++ developer.</p> Contact: jobs@example.com or +92 300 1234567. We need 5 years of experience with machine learning, sklearn and PowerBI.'\nsteps = {'1. raw': raw}\nsteps['2. HTML removed'] = clean_html(raw)\nsteps['3. identifiers removed'] = strip_identifiers(steps['2. HTML removed'])\nsteps['4. raw tokens'] = ' | '.join(t[0] for t in get_extractor().tokenize(steps['3. identifiers removed']))\nsteps['5. final tokens'] = ' | '.join(tokenize(raw))\npd.Series(steps).to_frame('text')"),
("md", "Notice in the last row: `ML` and `machine learning` became the same token, `sklearn` became `scikit-learn`, `PowerBI` became `power_bi`, and the email and phone number are gone."),
("code", "print('stopwords:', len(STOPWORDS))\nfor text in ['C, C++ and C# are different languages', 'React Native is not React', 'JavaScript is not Java; MySQL is not SQL']:\n    print(f'{text!r:55} -> {tokenize(text)}')"),
("code", "jobs = pd.read_csv(settings.jobs_csv).head(300)\nlengths = pd.DataFrame({'characters': jobs.description.str.len(), 'tokens after preprocessing': jobs.description.map(lambda d: len(tokenize(d)))})\nlengths.plot.hist(subplots=True, layout=(1, 2), bins=30, figsize=(11, 3.2), legend=True); plt.tight_layout(); plt.show()\nlengths.describe().round(0).loc[['mean', '50%', 'max']]"),
("md", "## Conclusion\n\n- The same function is used for job postings and for resumes, so both live in the same vocabulary.\n"
       "- Technical tokens survive intact, which a normal tokenizer (splitting on punctuation) would destroy.\n"
       "- Personal identifiers are removed before matching, so a name or email can never affect a score."),
],
"03_skill_extraction": [
("md", "# 3. Skill extraction (NLP)\n\n**Goal:** find skills in free text.\n\nMethod: a categorized dictionary (`data/skills/skills.json`) + phrase matching on tokens.\n\n"
       "- longest phrase first (so *React Native* wins over *React*)\n- whole tokens only (word boundaries: *Java* never matches inside *JavaScript*)\n"
       "- aliases and abbreviations map to one canonical name\n- basic negation: a skill after *no / not / never / without* in the same clause is reported as negated\n\n"
       "This is rule-based NLP. It is explainable, fast and needs no training data, but it only knows skills that are in the dictionary."),
("code", SETUP + "\nfrom app.services.skill_extractor import get_extractor, extract_skills\nex = get_extractor()\nby_cat = pd.Series(ex.category).value_counts()\nprint('skills:', len(ex.category), '| surface forms incl. aliases:', len(ex.forms), '| categories:', by_cat.size)\nby_cat.sort_values().plot.barh(figsize=(8, 6), color='teal', title='Skills per category'); plt.tight_layout(); plt.show()"),
("code", "examples = ['JS, ML, DL, NLP, Postgres, Sklearn and PowerBI', 'C, C++, C# and .NET', 'JavaScript and MySQL (not Java, not SQL)', 'React Native and React.js',\n            'No experience with Docker, but strong in Python', 'I excel at teamwork and use Excel daily']\nrows = []\nfor text in examples:\n    r = extract_skills(text)\n    rows.append({'text': text, 'skills': ', '.join(s['name'] for s in r['skills']), 'negated': ', '.join(r['negated'])})\npd.DataFrame(rows)"),
("md", "Each detected skill comes with its category and an **evidence snippet** from the text. We report presence only; we do not guess a proficiency level from how often a word appears."),
("code", STUDENT + "\npd.DataFrame(extract_skills(resume)['skills'])"),
("md", "## How good is it?\n\nMeasured on 32 hand-written sentences (`data/samples/eval/eval_set.json`).\n\n"
       "$$\\text{Precision}=\\frac{TP}{TP+FP}\\qquad \\text{Recall}=\\frac{TP}{TP+FN}\\qquad F_1=\\frac{2PR}{P+R}$$"),
("code", "from app.ml.evaluation import precision_recall_f1\ngold = json.loads((settings.data_dir / 'samples' / 'eval' / 'eval_set.json').read_text(encoding='utf-8'))['skill_extraction']\ntp = fp = fn = 0; errors = []\nfor item in gold:\n    pred, true = set(ex.names(item['text'])), set(item['skills'])\n    tp += len(pred & true); fp += len(pred - true); fn += len(true - pred)\n    if pred != true: errors.append({'text': item['text'], 'wrongly found': sorted(pred - true), 'missed': sorted(true - pred)})\nP, R = tp / (tp + fp), tp / (tp + fn)\nprint(f'TP={tp} FP={fp} FN={fn}  precision={P:.3f} recall={R:.3f} F1={2*P*R/(P+R):.3f}')\npd.DataFrame(errors)"),
("md", "## Conclusion\n\n- Precision is higher than recall: what the extractor reports is usually right, and its misses are skills or wordings that are not in the dictionary (see the error table).\n"
       "- The test sentences were written for this project, so treat the numbers as a sanity check, not a benchmark.\n- To improve recall, add entries to `skills.json`; no code change is needed."),
],
"04_tfidf_vectorization": [
("md", "# 4. TF-IDF vectorization\n\n**Goal:** turn each document into a vector of numbers.\n\n"
       "$$\\text{tf-idf}(t,d)=\\text{tf}(t,d)\\times\\text{idf}(t)\\qquad \\text{idf}(t)=\\ln\\frac{1+N}{1+\\text{df}(t)}+1$$\n\n"
       "- $\\text{tf}(t,d)$: how often term $t$ occurs in document $d$. With *sublinear TF* we use $1+\\ln(\\text{tf})$.\n"
       "- $\\text{df}(t)$: in how many of the $N$ documents the term occurs. Rare terms get a high idf, common terms a low one.\n"
       "- Each vector is then divided by its length (L2 normalisation)."),
("code", SETUP + "\nfrom sklearn.feature_extraction.text import TfidfVectorizer\ndocs = ['python sql python', 'python excel', 'react css', 'sql excel dashboards']\nvec = TfidfVectorizer()\nX = vec.fit_transform(docs)\npd.DataFrame(X.toarray().round(3), columns=vec.get_feature_names_out(), index=docs)"),
("md", "## The same numbers by hand\n\nLet us recompute the first row with NumPy to prove we understand the formula."),
("code", "terms = list(vec.get_feature_names_out()); N = len(docs)\ncounts = np.array([[d.split().count(t) for t in terms] for d in docs], dtype=float)\ndf = (counts > 0).sum(axis=0)\nidf = np.log((1 + N) / (1 + df)) + 1\nraw = counts * idf\nmanual = raw / np.linalg.norm(raw, axis=1, keepdims=True)\nprint('idf:', dict(zip(terms, idf.round(3))))\nprint('manual row 0 :', manual[0].round(3))\nprint('sklearn row 0:', X.toarray()[0].round(3))\nprint('identical:', np.allclose(manual, X.toarray()))"),
("md", "## The real index\n\nThe app fits one vectorizer on all job postings (`app/ml/vectorizer.py`) and saves it. A resume is only **transformed** with the fitted vectorizer; nothing is refitted per request."),
("code", "from app.services.job_matcher import get_index\nindex = get_index()\nrows, cols = index.tfidf.shape\nprint('matrix shape:', index.tfidf.shape)\nprint('non-zero values:', index.tfidf.nnz, f'({100 * index.tfidf.nnz / (rows * cols):.3f}% of all cells, so it is stored as a sparse matrix)')\nparams = index.vectorizer.get_params()\n{k: params[k] for k in ('ngram_range', 'sublinear_tf', 'max_features', 'min_df', 'max_df', 'norm')}"),
("code", "idf = pd.Series(index.vectorizer.idf_, index=index.vectorizer.get_feature_names_out())\nprint('most common terms (lowest idf):', list(idf.nsmallest(10).index))\nprint('rare terms (highest idf):     ', list(idf.nlargest(10).index))\nrow = index.tfidf[0]\ntop = pd.Series(row.data, index=idf.index[row.indices]).nlargest(10)\nprint('\\njob:', index.frame.title[0])\ntop.sort_values().plot.barh(color='navy', title='Highest TF-IDF terms of this posting'); plt.tight_layout(); plt.show()"),
("md", "## Conclusion\n\n- Our hand calculation matches scikit-learn exactly, so the formula above is what the library computes.\n"
       "- The matrix is extremely sparse (see the percentage above), which is why SciPy sparse matrices are used.\n"
       "- Words that appear in most postings get a low weight; words that describe one specific job get a high weight."),
],
"05_cosine_similarity": [
("md", "# 5. Cosine similarity\n\n**Goal:** measure how similar a resume is to a job.\n\n"
       "$$\\cos(\\theta)=\\frac{A\\cdot B}{\\lVert A\\rVert\\,\\lVert B\\rVert}$$\n\n"
       "It is the cosine of the angle between two vectors: 1 = same direction, 0 = nothing in common. "
       "It ignores document length, which matters because a job posting is much longer than a resume. "
       "TF-IDF values are never negative, so the result is always between 0 and 1."),
("code", SETUP + "\nA, B, C = np.array([3, 1]), np.array([6, 2]), np.array([1, 4])\ncos = lambda u, v: float(u @ v / (np.linalg.norm(u) * np.linalg.norm(v)))\nfig, ax = plt.subplots(figsize=(4.5, 4.5))\nfor v, name, color in [(A, 'A (short resume)', 'navy'), (B, 'B (long job, same topic)', 'teal'), (C, 'C (different topic)', 'crimson')]:\n    ax.quiver(0, 0, *v, angles='xy', scale_units='xy', scale=1, color=color, label=name)\nax.set(xlim=(0, 7), ylim=(0, 5), xlabel='count of \"python\"', ylabel='count of \"css\"'); ax.legend(loc='upper right'); plt.show()\nprint('cos(A, B) =', round(cos(A, B), 3), '  <- same direction, different length')\nprint('cos(A, C) =', round(cos(A, C), 3))"),
("md", "## On real data\n\nBecause every TF-IDF row is already L2-normalised, the cosine with **all** jobs is a single sparse matrix product (`app/ml/similarity.py`)."),
("code", "from app.services.job_matcher import get_index\nfrom app.ml.similarity import cosine_scores, top_k\nindex = get_index()\n" + STUDENT + "\nquery = index.vectorizer.transform([resume])\nscores = cosine_scores(query, index.tfidf)\ni = int(scores.argmax())\nmanual = (query @ index.tfidf[i].T).toarray()[0, 0] / (np.sqrt(query.multiply(query).sum()) * np.sqrt(index.tfidf[i].multiply(index.tfidf[i]).sum()))\nprint('best job:', index.frame.title[i]); print('function:', round(float(scores[i]), 4), '| by the formula:', round(float(manual), 4))"),
("code", "best = top_k(scores, 10)\ndisplay(pd.DataFrame({'title': index.frame.title[best].values, 'category': index.frame.category[best].values, 'cosine similarity': scores[best].round(3)}))\npd.Series(scores).plot.hist(bins=40, color='teal', title='Cosine similarity of the sample resume with every job'); plt.xlabel('cosine similarity'); plt.show()\nprint('jobs:', len(scores), '| max:', scores.max().round(3), '| median:', np.median(scores).round(3))"),
("md", "## Conclusion\n\n- Vectors A and B have different lengths but cosine 1.0: length does not matter, direction does.\n"
       "- Most jobs have a similarity close to 0 (histogram): the resume shares important terms with only a small part of the dataset. Ranking by this score is the **TF-IDF baseline**.\n"
       "- Absolute values are small because the vocabulary is large; what matters is the order of the jobs."),
],
"06_job_clustering": [
("md", "# 6. Job clustering with K-Means (unsupervised learning)\n\n**Goal:** group similar postings without any labels.\n\n"
       "K-Means chooses $k$ centres $\\mu_1..\\mu_k$ that minimise the within-cluster sum of squares:\n\n"
       "$$J=\\sum_{j=1}^{k}\\sum_{x\\in C_j}\\lVert x-\\mu_j\\rVert^2$$\n\n"
       "Steps: (1) pick $k$ centres, (2) assign every job to the nearest centre, (3) move each centre to the mean of its jobs, repeat until stable.\n\n"
       "The TF-IDF matrix has tens of thousands of columns, so we first reduce it with **TruncatedSVD** (LSA) to 100 dense dimensions and L2-normalise."),
("code", SETUP + "\nfrom app.services.job_matcher import get_index, similar_jobs\nindex = get_index()\nprint('jobs:', len(index.frame), '| reduced matrix:', index.reduced.shape)\nk_report = pd.DataFrame(index.k_report)\nk_report"),
("md", "## Choosing k\n\nWe do not pick $k$ by feeling. For each candidate we record the **inertia** (elbow method), the **silhouette score** and the cluster sizes. "
       "Rule in `app/ml/clustering.py`: the best silhouette among the candidates whose smallest cluster still has at least 0.5% of the jobs.\n\n"
       "$$s(i)=\\frac{b(i)-a(i)}{\\max(a(i),b(i))}$$ where $a$ = mean distance to the own cluster and $b$ = mean distance to the nearest other cluster."),
("code", "k = int(k_report.loc[k_report.selected, 'k'].iloc[0])\nfig, (a, b) = plt.subplots(1, 2, figsize=(12, 3.6))\na.plot(k_report.k, k_report.inertia, marker='o'); a.set(title='Elbow method', xlabel='k', ylabel='inertia (J)')\nb.plot(k_report.k, k_report.silhouette, marker='o', color='green'); b.axvline(k, ls='--', color='gray'); b.set(title=f'Silhouette score (selected k = {k})', xlabel='k')\nplt.tight_layout(); plt.show()"),
("code", "clusters = pd.DataFrame([{'cluster': c['cluster'], 'jobs': c['size'], 'label': c['label'], 'common skills': ', '.join(s['skill'] for s in c['common_skills'][:5])} for c in index.clusters])\nclusters.set_index('cluster').jobs.plot.bar(color='teal', figsize=(11, 3), title='Cluster size distribution'); plt.show()\nclusters"),
("code", "plt.figure(figsize=(7, 5))\nplt.scatter(index.reduced[:, 0], index.reduced[:, 1], c=index.labels, cmap='tab20', s=4, alpha=0.6)\nplt.title('Jobs in the first two SVD dimensions, coloured by cluster'); plt.xlabel('component 1'); plt.ylabel('component 2'); plt.show()"),
("md", "## What the app does with clusters\n\n`GET /api/jobs/{id}/similar` returns the nearest jobs in this reduced space plus the cluster's keywords, common skills and related categories (alternative career paths)."),
("code", "job_id = index.frame.id[index.frame.category.eq('Data Analyst').idxmax()]\nresult = similar_jobs(job_id, 6)\nprint('job:', result['title'], '| cluster:', result['cluster']['label'])\nprint('related categories:', result['related_categories'])\npd.DataFrame(result['similar'])[['title', 'category', 'similarity_pct', 'same_cluster']]"),
("md", "## Conclusion\n\n- K-Means is **unsupervised**: it never saw a category label, yet the cluster keywords are recognisable job families.\n"
       "- The silhouette scores in the table are low in absolute terms. That is normal for text: job postings overlap and do not form tight, well-separated groups. The clusters are useful for exploration, not as ground truth.\n"
       "- A fixed random seed (42) makes the result reproducible."),
],
"07_hybrid_recommendation": [
("md", "# 7. Hybrid recommendation\n\n**Goal:** combine *what skills match* with *how similar the text is*.\n\n"
       "$$\\text{Skill coverage}=\\frac{\\text{matched required skills}}{\\text{required skills}}$$\n\n"
       "$$\\text{Final match}=0.60\\times\\text{Skill coverage}+0.40\\times\\text{Cosine similarity}$$\n\n"
       "Both parts are on a 0-1 scale, so the result is too; we show it as a percentage. If a job lists no skills, coverage is undefined and the score uses text similarity only."),
("md", "## Worked example (the demo scenario)\n\nCandidate: **Python, Excel, Power BI**. Job: **Data Analyst**, requires Python, SQL, Excel, Power BI."),
("code", SETUP + "\nfrom app.ml import scoring\nfrom app.services.job_matcher import JobIndex, build_parts, score_all, job_result, candidate_skills\nfrom app.utils.dataset import load_jobs\nsample = load_jobs(settings.sample_csv)                      # the 24 fictional sample jobs\nsmall = JobIndex(sample, build_parts(sample), 'sample')\ncv = 'Fictional student. Skills: Python, Excel, Power BI. Project: built a sales dashboard.'\ndef show(text, extra=()):\n    skills = candidate_skills(text, extra)\n    job = job_result(small, small.row('1'), skills, score_all(small, text, skills, 'hybrid', extra), full=False)\n    return {k: job[k] for k in ('title', 'matched', 'missing', 'coverage_pct', 'similarity_pct', 'match_pct')}\nbefore, after = show(cv), show(cv, ['SQL'])\ndisplay(pd.DataFrame([before, after], index=['current resume', 'what if the candidate learns SQL']))\nprint('check:', 0.60 * before['coverage_pct'] + 0.40 * before['similarity_pct'], 'and', 0.60 * after['coverage_pct'] + 0.40 * after['similarity_pct'])"),
("md", "Coverage rises from 75% to 100% and the final score is recomputed from the formula (last line). Nothing is hard-coded."),
("md", "## On the full dataset: three selectable approaches\n\n1. `tfidf`: cosine similarity only\n2. `hybrid`: 0.60 skill coverage + 0.40 cosine\n3. `semantic`: 0.40 sentence-embedding similarity + 0.25 TF-IDF + 0.35 skill coverage (experimental, optional)\n\n"
       "On a large dataset `hybrid` and `semantic` work in **two stages**: first shortlist the 200 most text-similar jobs (cheap, keeps the results on-topic), then re-rank only those with the formula. The formula and the displayed percentages are unchanged; the response field `ranking_strategy` says which strategy was used."),
("code", "from app.services.job_matcher import recommend, compare_methods, simulate\n" + STUDENT + "\nresult = compare_methods(resume, top_n=5)\nfor method, run in result['methods'].items():\n    print(f\"\\n{method} (used: {run['method_used']})\" + (f\" - {run['note']}\" if run['note'] else ''))\n    display(pd.DataFrame(run['jobs'])[['title', 'category', 'coverage_pct', 'similarity_pct', 'match_pct']])\nprint('overlap in top 5:', result['overlap_in_top_n'])"),
("code", "top = recommend(resume, 'hybrid', 8)['jobs']\nframe = pd.DataFrame({'0.60 x skill coverage': [0.6 * j['coverage_pct'] for j in top], '0.40 x TF-IDF similarity': [0.4 * j['similarity_pct'] for j in top]}, index=[j['title'][:38] for j in top])\nframe.iloc[::-1].plot.barh(stacked=True, color=['teal', 'navy'], figsize=(9, 4), title='What each part contributes to the final match (%)'); plt.tight_layout(); plt.show()\nprint(top[0]['explanation'])"),
("md", "## What-if simulator on a real posting"),
("code", "target = next((j for j in recommend(resume, 'hybrid', 50, filters={'category': 'Data Analyst'})['jobs'] if j['missing']), top[0])\nsim = simulate(resume, target['id'], target['missing'][:3] or ['SQL'])\nprint(sim['job_title'], '|', sim['original_match_pct'], '->', sim['simulated_match_pct'], f\"(+{sim['improvement_points']} points)\")\npd.DataFrame(sim['per_skill'])"),
("md", "## Conclusion\n\n- The hybrid score is explainable: every recommendation shows matched skills, missing skills and the exact arithmetic.\n"
       "- The stacked bar shows that skill coverage dominates the hybrid score, because TF-IDF similarities are numerically small. Jobs that list only a few skills are therefore easy to cover fully. This is a known weakness of the simple formula; the shortlist stage reduces it, and the evaluation notebook measures by how much.\n"
       "- The simulator reuses the same engine with extra skills; it changes nothing in the stored resume and promises nothing about hiring."),
],
"08_model_evaluation": [
("md", "# 8. Model evaluation\n\n**Goal:** compare the matching approaches with numbers instead of opinions.\n\n"
       "Run `python scripts/evaluate_models.py` first; this notebook only reads its output (`artifacts/evaluation/results.json`).\n\n"
       "| Metric | Meaning |\n|---|---|\n| Precision@k | share of the top $k$ results that are relevant |\n| Recall@k | share of all relevant jobs that appear in the top $k$ |\n"
       "| MRR | $1/\\text{rank}$ of the first relevant result, averaged over resumes |\n| NDCG@10 | like precision, but rewards putting the best (grade 2) jobs first |\n\n"
       "$$\\text{DCG@k}=\\sum_{i=1}^{k}\\frac{2^{rel_i}-1}{\\log_2(i+1)}\\qquad \\text{NDCG@k}=\\frac{\\text{DCG@k}}{\\text{ideal DCG@k}}$$\n\n"
       "**Honest warning.** The 8 test resumes are synthetic and their relevance labels were written by the AI coding assistant, not by recruiters. "
       "With 8 queries, small differences are not statistically meaningful."),
("code", SETUP + "\nfrom IPython.display import Image, Markdown\nresults = json.loads((settings.artifacts_dir / 'evaluation' / 'results.json').read_text(encoding='utf-8'))\ndef table(bed):\n    frame = pd.DataFrame({m: {**r['mean'], 'avg time (ms)': r['avg_ms']} for m, r in results[bed]['methods'].items()}).T\n    return frame.round(3)\nprint('semantic model available:', results['semantic_available'])\nprint('A. Sample corpus:', results['sample']['jobs'], 'fictional jobs, hand-written graded labels')\ntable('sample')"),
("md", "## B. Real corpus\n\nRelevance = the job's category (derived from its **title**). To avoid leakage, the title is removed from the matching text in this experiment. "
       "Hundreds of jobs are relevant per resume, so Recall@k is tiny by construction; look at Precision, MRR and NDCG."),
("code", "if 'real' in results:\n    print(results['real']['jobs'], 'jobs | relevant per resume:', results['real']['relevant_jobs_per_profile'])\n    display(table('real'))\nelse:\n    print('Only the sample dataset is installed, so experiment B was skipped.')"),
("code", "Image(filename=str(settings.artifacts_dir / 'evaluation' / 'ranking_comparison.png'))"),
("code", "if 'real' in results:\n    labels = {p['id']: p['label'] for p in results['profiles']}\n    per = pd.DataFrame({m: {labels[r['profile']]: r['NDCG@10'] for r in v['per_profile']} for m, v in results['real']['methods'].items()}).round(3)\n    per.plot.bar(figsize=(11, 3.8), title='NDCG@10 per resume (real corpus)'); plt.xticks(rotation=25, ha='right'); plt.tight_layout(); plt.show()\n    display(per)"),
("md", "## TF-IDF parameter study"),
("code", "pd.DataFrame(results.get('tfidf_parameter_study', [])).round(3)"),
("md", "## Skill extraction and clustering"),
("code", "s = results['skill_extraction']\nprint(f\"{s['examples']} sentences, {s['gold_skills']} gold skills: TP={s['true_positives']} FP={s['false_positives']} FN={s['false_negatives']}\")\ndisplay(pd.DataFrame({'micro': s['micro'], 'macro': s['macro']}).T.round(3))\nc = results['clustering']\nprint(f\"K-Means: selected k={c['selected_k']}, silhouette={c['silhouette']:.4f}, cluster sizes {c['cluster_sizes']}\")\nImage(filename=str(settings.artifacts_dir / 'evaluation' / 'clustering_k_selection.png'))"),
("md", "## Error analysis"),
("code", "if 'real' in results:\n    hybrid = results['real']['methods']['hybrid']\n    for profile, titles in hybrid['top5_titles'].items():\n        print(f'{profile:15}', ' | '.join(t[:34] for t in titles))\npd.DataFrame(s['errors'])[['text', 'false_positives', 'false_negatives']]"),
("md", "## Conclusion and limitations\n\n- The tables above are the actual results on this machine. Read them rather than a summary: which method wins differs between the tiny sample corpus and the real corpus.\n"
       "- On the 24-job sample the hybrid beats plain TF-IDF. On the real corpus plain TF-IDF ranks best: skill coverage is a coarse signal there (many postings list few, generic skills), so weighting it 0.60 pulls in off-topic jobs. Shortlisting before re-ranking (`hybrid` vs `hybrid_all`) recovers part of the gap, not all of it. We report this instead of tuning the weights on 8 resumes.\n"
       "- What the hybrid adds is explanation (matched and missing skills, what-if simulation), which TF-IDF alone cannot give.\n"
       "- Limitations: only 8 synthetic resumes; labels written by an AI assistant and not validated by humans; on the real corpus relevance is a category proxy, not a per-job judgment; no real hiring outcomes were used.\n"
       "- These numbers support comparing the approaches with each other. They are **not** evidence of real-world accuracy."),
],
}


def build(name, cells, execute=True):
    notebook = nbformat.v4.new_notebook()
    notebook.cells = [nbformat.v4.new_markdown_cell(src) if kind == "md" else nbformat.v4.new_code_cell(src)
                      for kind, src in cells]
    notebook.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    if execute:
        NotebookClient(notebook, timeout=600, kernel_name="python3", resources={"metadata": {"path": str(OUT)}}).execute()
    nbformat.write(notebook, OUT / f"{name}.ipynb")
    print("wrote", name)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    only = sys.argv[1:]
    for name, cells in NOTEBOOKS.items():
        if not only or any(name.startswith(prefix) for prefix in only):
            build(name, cells)
