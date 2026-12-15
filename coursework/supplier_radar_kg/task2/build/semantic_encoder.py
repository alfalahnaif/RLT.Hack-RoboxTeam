"""CPU encoder for the pinned multilingual-e5-small model.

Prefixes and normalization follow the project lock and the model card.
This module does not invent vectors when the model cannot be loaded.
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np

TASK2 = Path(__file__).resolve().parents[1]
CACHE = TASK2 / ".cache" / "huggingface"
LOCK = TASK2.parents[2] / "backend" / "semantic_model.lock.json"
MODEL_ID = "intfloat/multilingual-e5-small"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
DIM = 384
QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "

_model = None


def load_model():
    """Load the pinned revision on CPU. Raises the original import or download error."""
    global _model
    if _model is not None:
        return _model
    os.environ.setdefault("HF_HOME", str(CACHE))
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    import torch
    from sentence_transformers import SentenceTransformer
    torch.manual_seed(0)
    _model = SentenceTransformer(MODEL_ID, revision=REVISION, device="cpu")
    _model.max_seq_length = 256
    return _model


def encode(texts: list[str], kind: str) -> np.ndarray:
    if kind not in {"query", "passage"}:
        raise ValueError(f"Unknown encoder kind: {kind}")
    prefix = QUERY_PREFIX if kind == "query" else PASSAGE_PREFIX
    if not texts:
        return np.zeros((0, DIM), dtype=np.float32)
    vectors = load_model().encode(
        [prefix + text for text in texts],
        batch_size=32,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
        device="cpu",
    )
    vectors = np.asarray(vectors, dtype=np.float32)
    if vectors.ndim != 2 or vectors.shape[1] != DIM:
        raise RuntimeError(f"Expected embedding dimension {DIM}, got {vectors.shape}")
    return vectors


def cosine(left: np.ndarray, right: np.ndarray) -> np.ndarray:
    """Both sides are L2-normalized, so cosine similarity is the dot product."""
    return left @ right.T


def smoke_test() -> dict:
    text = "заправка лазерных картриджей для принтеров"
    vectors = encode([text], "query")
    norms = np.linalg.norm(vectors, axis=1)
    return {
        "model": MODEL_ID,
        "revision": REVISION,
        "device": "cpu",
        "dimension": int(vectors.shape[1]),
        "texts": 1,
        "norm": round(float(norms[0]), 6),
        "prefix": QUERY_PREFIX,
        "executed": True,
    }
