import logging
import math
import re
from functools import lru_cache
from threading import Lock

from app.config import settings

logger = logging.getLogger(__name__)
_reranker_lock = Lock()


@lru_cache(maxsize=2)
def _reranker(model_name):
    try:
        from fastembed.rerank.cross_encoder import TextCrossEncoder
        return TextCrossEncoder(model_name=model_name, local_files_only=True, threads=2)
    except Exception as exc:
        logger.warning("RAG reranker unavailable (%s); using retrieval rank", type(exc).__name__)
        return None


def estimate_tokens(text: str) -> int:
    """Conservative context sizing heuristic. Actual Gemini usage comes from the response."""
    return max(len(re.findall(r"\w+|[^\w\s]", text)), math.ceil(len(text.encode("utf-8")) / 4))


def _rank(query, chunks):
    model_name = settings.RAG_RERANK_MODEL.strip()
    if not model_name or len(chunks) < 2:
        return chunks
    with _reranker_lock:
        model = _reranker(model_name)
    if model is None:
        return chunks
    head = chunks[:settings.RAG_RERANK_CANDIDATES]
    passages = [f"{hit.get('section') or ''}\n{hit['content']}" for hit in head]
    try:
        scores = [float(score) for score in model.rerank(query, passages, batch_size=8)]
        if len(scores) != len(head) or not all(math.isfinite(score) for score in scores):
            raise ValueError("Unexpected reranker output")
        return [hit for _, hit in sorted(zip(scores, head), key=lambda record: -record[0])] + chunks[len(head):]
    except Exception as exc:
        logger.warning("RAG reranking failed (%s); using retrieval rank", type(exc).__name__)
        return chunks


def select_context(query, candidates, limit, render):
    selected, passages = [], []
    remaining = settings.RAG_CONTEXT_TOKENS
    for hit in _rank(query, candidates):
        text = " ".join(hit["content"].split())
        location = (hit.get("document_id"), hit.get("page_number"), hit.get("section"))
        # Similar passages can disagree on a crucial word or number. Keep any new evidence.
        if any(text == prior or (location == source and f" {text} " in f" {prior} ")
               for prior, source in passages):
            continue
        cost = estimate_tokens(render(hit, len(selected) + 1)) + 4
        if cost > remaining:
            continue
        selected.append(hit)
        passages.append((text, location))
        remaining -= cost
        if len(selected) == limit:
            break
    return selected
