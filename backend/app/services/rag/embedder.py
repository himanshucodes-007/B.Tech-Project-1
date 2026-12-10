from functools import lru_cache
import hashlib
import math
from app.core.config import get_settings


@lru_cache(maxsize=1)
def _load_sentence_transformer(model_name: str):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)


def _deterministic_hash_embedding(text: str, dim: int) -> list[float]:
    """Lightweight deterministic vector fallback strictly for offline hash-test mode."""
    vec = [0.0] * dim
    tokens = text.lower().split()
    if not tokens:
        return vec
    for tok in tokens:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    settings = get_settings()
    if settings.embedding_model == "hash-test":
        return [_deterministic_hash_embedding(t, settings.embedding_dimension) for t in texts]

    model = _load_sentence_transformer(settings.embedding_model)
    vectors = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
    return [v.tolist() for v in vectors]


def embed_query(query: str) -> list[float]:
    res = embed_texts([query])
    return res[0] if res else []
