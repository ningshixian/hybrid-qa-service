from __future__ import annotations

import hashlib
import pickle
from pathlib import Path

import numpy as np


class VectorProcessor:
    def __init__(
        self,
        model_name: str,
        whitening_dim: int = 128,
        normalize_vectors: bool = True,
    ) -> None:
        self.model_name = model_name
        self.whitening_dim = whitening_dim
        self.normalize_vectors = normalize_vectors
        self._model = None
        self.kernel: np.ndarray | None = None
        self.bias: np.ndarray | None = None

    def encode_documents(self, texts: list[str]) -> np.ndarray:
        vectors = self._encode(texts)
        if self.kernel is not None and self.bias is not None:
            vectors = self.transform_whitening(vectors)
        if self.normalize_vectors:
            vectors = self.normalize(vectors)
        return vectors.astype(np.float32)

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
        cov = np.cov(vectors.T)
        u, s, _ = np.linalg.svd(cov)
        kernel = np.dot(u, np.diag(1 / np.sqrt(s + 1e-12)))
        self.kernel = kernel[:, :components]
        self.bias = -mu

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
        payload = {"kernel": self.kernel, "bias": self.bias}
        with Path(path).open("wb") as handle:
            pickle.dump(payload, handle)

    def load_whitening(self, path: str | Path) -> None:
        with Path(path).open("rb") as handle:
            payload = pickle.load(handle)
        self.kernel = payload["kernel"]
        self.bias = payload["bias"]

    def _encode(self, texts: list[str]) -> np.ndarray:
        model_path = Path(self.model_name)
        if not model_path.exists():
            return np.vstack([self._fallback_embedding(text) for text in texts])
        try:
            from sentence_transformers import SentenceTransformer
            if self._model is None:
                self._model = SentenceTransformer(self.model_name)
            vectors = self._model.encode(texts, show_progress_bar=False)
            return np.asarray(vectors, dtype=np.float32)
        except Exception:
            return np.vstack([self._fallback_embedding(text) for text in texts])

    @staticmethod
    def _fallback_embedding(text: str, dim: int = 384) -> np.ndarray:
        vector = np.zeros(dim, dtype=np.float32)
        if not text:
            return vector
        for token in text.split():
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            for idx, byte in enumerate(digest[:16]):
                vector[(byte + idx) % dim] += 1.0
        for idx, char in enumerate(text):
            vector[(ord(char) + idx) % dim] += 0.25
        return vector
