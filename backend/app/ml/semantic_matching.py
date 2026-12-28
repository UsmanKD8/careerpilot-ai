"""Optional semantic matching with Sentence Transformers (all-MiniLM-L6-v2, CPU).

Never blocks startup: the model is loaded lazily on the first semantic request and only
from the local cache. If the package, the model files or the cached job embeddings are
missing, `scores()` returns None and the caller falls back to classical matching.
Download + embed once with:  python scripts/build_index.py --semantic
"""
import numpy as np

from app.config import settings


# Match by meaning using a sentence embedding model
class SemanticMatcher:
    # Start with no model loaded
    def __init__(self):
        self.model, self.error, self._tried = None, None, False
        self._embeddings = {}   # dataset hash -> matrix

    # Load the embedding model only when it is needed
    def load(self, allow_download=False):
        # Try to load only once, unless a download is allowed
        if not self._tried or (allow_download and self.model is None):
            self._tried = True
            try:
                from sentence_transformers import SentenceTransformer
                self.model = SentenceTransformer(settings.semantic_model, device="cpu",
                                                 local_files_only=not allow_download)
                self.error = None
            except Exception as error:  # package missing, model not cached, no internet...
                self.error = f"{type(error).__name__}: {str(error)[:200]}"
        return self.model

    def encode(self, texts):
        """Batched, L2-normalised embeddings (so a dot product is the cosine similarity)."""
        return self.model.encode(list(texts), batch_size=64, normalize_embeddings=True,
                                 convert_to_numpy=True, show_progress_bar=False).astype(np.float32)

    # File path where job embeddings are cached
    def _path(self, dataset_hash):
        return settings.artifacts_dir / f"embeddings_{dataset_hash}_{settings.semantic_model.replace('/', '_')}.npy"

    def job_embeddings(self, dataset_hash, texts=None):
        """Cached job embeddings. Computed (and saved) only when `texts` is given."""
        # Embeddings are not in memory yet
        if dataset_hash not in self._embeddings:
            path = self._path(dataset_hash)
            # Load the embeddings from the saved file
            if path.exists():
                self._embeddings[dataset_hash] = np.load(path)
            # Otherwise create the embeddings and save them
            elif texts is not None and self.load(allow_download=True):
                matrix = self.encode(texts)
                path.parent.mkdir(parents=True, exist_ok=True)
                np.save(path, matrix)
                self._embeddings[dataset_hash] = matrix
        return self._embeddings.get(dataset_hash)

    # Report whether the model and embeddings are ready
    def status(self, dataset_hash):
        cached = self._path(dataset_hash).exists()
        return {"model": settings.semantic_model, "embeddings_cached": cached,
                "model_loaded": self.model is not None, "error": self.error}

    def scores(self, text, dataset_hash):
        """Semantic cosine similarity of the resume against every job, or None if unavailable."""
        embeddings = self.job_embeddings(dataset_hash)
        # Without embeddings, semantic matching is not possible
        if embeddings is None:
            self.error = self.error or "Job embeddings are not built. Run: python scripts/build_index.py --semantic"
            return None
        # Without the model, semantic matching is not possible
        if self.load() is None:
            return None
        return np.clip(embeddings @ self.encode([text[:4000]])[0], 0.0, 1.0)


semantic = SemanticMatcher()
