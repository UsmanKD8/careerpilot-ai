"""TF-IDF vectorizer configuration.

tf-idf(t, d) = tf(t, d) * idf(t),   idf(t) = ln((1 + N) / (1 + df(t))) + 1
With sublinear_tf the term frequency becomes 1 + ln(tf). Every row is L2 normalised,
so the dot product of two rows is their cosine similarity.
"""
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from app.ml.preprocessing import tokenize


# Create the TF-IDF vectorizer with our settings
def build_vectorizer(n_docs, **overrides):
    small = n_docs < 100          # tiny sample dataset: keep every term
    params = dict(
        tokenizer=tokenize, token_pattern=None, lowercase=False,   # our tokenizer already lowercases
        ngram_range=(1, 2),       # unigrams + bigrams
        sublinear_tf=True,        # 1 + ln(tf): repeating a word 20 times should not win
        max_features=50000,       # vocabulary cap
        min_df=1 if small else 2,       # drop terms that appear in a single posting (typos, ids)
        max_df=1.0 if small else 0.8,   # drop terms that appear in >80% of postings
        norm="l2", dtype=np.float32,
    )
    params.update(overrides)
    return TfidfVectorizer(**params)


def job_text(title, description, skills, include_title=True):
    """The text of one job that goes into the vectorizer."""
    parts = [title if include_title else "", description, " ".join(skills)]
    return " . ".join(p for p in parts if p)
