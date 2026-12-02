from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import numpy as np

from hybrid_qa_service.core.text import tokenize_text


class VectorProcessor:
    """Encodes text into normalized dense vectors with optional PCA whitening."""

    def __init__(
        self,
        model_name: str,
        whitening_dim: int = 128,
        normalize_vectors: bool = True,
    ) -> None:
        self.model_name = model_name
        self.whitening_dim = whitening_dim
        self.normalize_vectors = normalize_vectors
        self._model: Any = None
        self.kernel: np.ndarray | None = None
        self.bias: np.ndarray | None = None

    def encode_raw(self, texts: list[str]) -> np.ndarray:
        """Encode texts into raw dense vectors prior to whitening or normalization."""
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        model_path = Path(self.model_name)
        if not model_path.exists():
            return np.vstack([self._fallback_embedding(text) for text in texts])
        try:
            from sentence_transformers import SentenceTransformer

            if self._model is None:
                self._model = SentenceTransformer(self.model_name)
            model = self._model
            vectors = model.encode(texts, show_progress_bar=False)
            return np.asarray(vectors, dtype=np.float32)
        except Exception:
            return np.vstack([self._fallback_embedding(text) for text in texts])

    def transform_and_normalize(self, raw_vectors: np.ndarray) -> np.ndarray:
        """Apply fitted whitening and L2 normalization to raw embeddings."""
        if raw_vectors.size == 0:
            return np.zeros((0, 0), dtype=np.float32)
        vectors = raw_vectors
        if self.kernel is not None and self.bias is not None:
            vectors = self.transform_whitening(vectors)
        if self.normalize_vectors:
            vectors = self.normalize(vectors)
        return vectors.astype(np.float32)

    def encode_documents(self, texts: list[str]) -> np.ndarray:
        return self.transform_and_normalize(self.encode_raw(texts))

    def encode_query(self, text: str) -> np.ndarray:
        return self.encode_documents([text])[0]

    def fit_whitening(self, vectors: np.ndarray) -> None:
        if vectors.shape[0] < 2:
            self.kernel = None
            self.bias = None
            return
        original_dim = vectors.shape[1]
        components = min(self.whitening_dim, original_dim)
        mu = vectors.mean(axis=0, keepdims=True)
        cov = np.atleast_2d(np.cov(vectors.T))
        u, s, _ = np.linalg.svd(cov)
        kernel = np.dot(u, np.diag(1 / np.sqrt(s + 1e-12)))
        self.kernel = kernel[:, :components].astype(np.float32)
        self.bias = (-mu).astype(np.float32)

    def transform_whitening(self, vectors: np.ndarray) -> np.ndarray:
        if self.kernel is None or self.bias is None:
            return vectors
        if vectors.shape[1] != self.kernel.shape[0]:
            return vectors
        return (vectors + self.bias).dot(self.kernel)

    @staticmethod
    def normalize(vectors: np.ndarray) -> np.ndarray:
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1, norms)
        return vectors / norms

    def save_whitening(self, path: str | Path) -> None:
        """Persist whitening parameters using pickle-free NPZ format."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        kernel = (
            self.kernel.astype(np.float32)
            if self.kernel is not None
            else np.zeros((0, 0), dtype=np.float32)
        )
        bias = self.bias.astype(np.float32) if self.bias is not None else np.zeros((0, 0), dtype=np.float32)
        with target.open("wb") as handle:
            np.savez(handle, kernel=kernel, bias=bias)

    def load_whitening(self, path: str | Path) -> None:
        """Load whitening parameters from pickle-free NPZ format."""
        with np.load(Path(path), allow_pickle=False) as payload:
            kernel = payload["kernel"]
            bias = payload["bias"]
        if kernel.size == 0 or bias.size == 0:
            self.kernel = None
            self.bias = None
        else:
            self.kernel = kernel
            self.bias = bias

    @staticmethod
    def _fallback_embedding(text: str, dim: int = 384) -> np.ndarray:
        vector = np.zeros(dim, dtype=np.float32)
        if not text:
            return vector
        for token in tokenize_text(text):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            for idx, byte in enumerate(digest[:16]):
                vector[(byte + idx) % dim] += 1.0
        for idx, char in enumerate(text):
            vector[(ord(char) + idx) % dim] += 0.25
        return vector
