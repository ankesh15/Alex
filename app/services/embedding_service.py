from collections import OrderedDict
from hmac import digest
from secrets import token_bytes
from threading import Lock
from time import monotonic
from typing import List
from fastembed import TextEmbedding
from app.config import settings
from app.core.telemetry import metrics


class EmbeddingService:
    """
    Embedding generation service using FastEmbed.
    Uses reusable singleton model instance (CPU optimized via ONNX).
    """

    _model: TextEmbedding | None = None
    _model_lock = Lock()
    _query_cache = OrderedDict()
    _query_lock = Lock()
    _cache_key = token_bytes(32)

    @classmethod
    def get_model(cls) -> TextEmbedding:
        if cls._model is None:
            with cls._model_lock:
                if cls._model is None:
                    cls._model = TextEmbedding(model_name=settings.EMBEDDING_MODEL)
        return cls._model

    @classmethod
    def embed_text(cls, text: str) -> List[float]:
        if not text or not text.strip():
            return [0.0] * settings.EMBEDDING_DIMENSION

        model = cls.get_model()
        embeddings = list(model.embed([text]))
        return embeddings[0].tolist()

    @classmethod
    def embed_query(cls, text: str, user_id: str) -> List[float]:
        # Bound memory independently of the configured embedding dimension.
        capacity = min(settings.EMBEDDING_CACHE_ENTRIES, 4 * 1024**2 // (36 * settings.EMBEDDING_DIMENSION))
        if not capacity:
            return cls.embed_text(text)
        key = digest(cls._cache_key,
                     "\0".join((user_id, settings.EMBEDDING_MODEL, str(settings.EMBEDDING_DIMENSION), text)).encode(),
                     "sha256")
        now = monotonic()
        with cls._query_lock:
            previous = cls._query_cache.pop(key, None)
            if previous and previous[0] > now:
                cls._query_cache[key] = previous
                metrics.increment("alex_embedding_cache_requests_total", result="hit")
                return list(previous[1])
        metrics.increment("alex_embedding_cache_requests_total", result="miss")
        vector = cls.embed_text(text)
        if len(vector) == settings.EMBEDDING_DIMENSION:
            with cls._query_lock:
                cls._query_cache[key] = (monotonic() + settings.EMBEDDING_CACHE_TTL_SECONDS, tuple(vector))
                cls._query_cache.move_to_end(key)
                while len(cls._query_cache) > capacity:
                    cls._query_cache.popitem(last=False)
        return vector

    @classmethod
    def embed_texts(cls, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []

        # Filter out empty or whitespace-only strings for embedding call
        non_empty_texts = [t if t and t.strip() else " " for t in texts]
        model = cls.get_model()
        embeddings = list(model.embed(non_empty_texts))
        return [e.tolist() for e in embeddings]
