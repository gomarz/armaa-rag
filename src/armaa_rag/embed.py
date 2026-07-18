"""Embedding provider.

One tiny interface so swapping models is a config change, not a refactor.
Default is a local sentence-transformers model: free, offline after the first
download, and identical between your machine and CI (deterministic evals).
"""
from __future__ import annotations

import numpy as np


class Embedder:
    def __init__(self, model_name: str):
        # Import here so `armaa-rag --help` etc. stay fast.
        from sentence_transformers import SentenceTransformer
        self.model_name = model_name
        self.model = SentenceTransformer(model_name)

    @property
    def dim(self) -> int:
        return self.model.get_sentence_embedding_dimension()

    def embed_texts(self, texts: list[str], batch_size: int = 32) -> np.ndarray:
        """Returns (n, dim) float32, L2-normalized => inner product == cosine."""
        vecs = self.model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=len(texts) > 100,
        )
        return np.asarray(vecs, dtype=np.float32)

    def embed_query(self, text: str) -> np.ndarray:
        return self.embed_texts([text])[0]
