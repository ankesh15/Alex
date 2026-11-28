import asyncio
import hashlib
import json
import logging
from contextlib import aclosing
from dataclasses import dataclass
from uuid import uuid4

from anyio import CancelScope
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agents.rag_agent import create_rag_graph
from app.api.schemas import ChatStreamRequest
from app.config import settings
from app.core import llm
from app.core.auth import utc
from app.models.conversation import ConversationTurn
from app.services.authorization import owned_conversation, owned_document
from app.services.conversation_memory import ConversationConflict, ConversationMemory, MemorySnapshot
from app.services.rag_service import RAGService
from app.services.grounding import CitationStream
from app.services.query_processing import SearchQuery, parse_rewrite, rewrite_prompt, without_history
from app.services.retrieval_types import RetrievalFilters

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Generation:
    snapshot: MemorySnapshot
    question: str
    request_id: str
    request_hash: str
    replacement_id: str | None


def exchange(turn: ConversationTurn, revision: int) -> dict:
    common = {"turn_id": turn.id, "turn_number": turn.turn_number, "scope": turn.scope,
              "created_at": utc(turn.created_at).isoformat()}
    return {"revision": revision, "messages": [
        {**common, "id": f"{turn.id}:user", "role": "user", "content": turn.question},
        {**common, "id": f"{turn.id}:assistant", "role": "assistant", "content": turn.answer,
         "citations": turn.citations, "tokenUsage": turn.token_usage},
    ]}


def prepare(db: Session, payload: ChatStreamRequest, user_id: str) -> Generation | dict:
    conversation = owned_conversation(db, payload.chat_id, user_id)
    request_id = str(payload.request_id)
    excluded = {"retrieval_filters"} if payload.retrieval_filters is None else set()
    request_hash = hashlib.sha256(payload.model_dump_json(exclude=excluded).encode()).hexdigest()
    turns = db.query(ConversationTurn).filter_by(conversation_id=payload.chat_id, user_id=user_id)
    saved = turns.filter_by(stream_request_id=request_id).first()
    if saved is not None:
        if saved.stream_request_hash != request_hash:
            raise HTTPException(409, "This request ID was already used for different input.")
        return exchange(saved, conversation.revision)
    if conversation.revision != payload.expected_revision:
        raise HTTPException(409, "Conversation changed. Reload it before sending another message.")

    replacement_id, before_turn = None, None
    if payload.regenerate_turn_id is not None:
        last = turns.order_by(ConversationTurn.turn_number.desc()).first()
        if last is None or last.id != str(payload.regenerate_turn_id):
            raise HTTPException(409, "Only the latest saved answer can be regenerated.")
        replacement_id, before_turn = last.id, last.turn_number
        question, scope = last.question, last.scope
        filters = last.retrieval_filters
    else:
        question = payload.question
        scope = f"document:{payload.document_id}" if payload.scope == "document" else payload.scope
        filters = payload.retrieval_filters.canonical() if payload.retrieval_filters else None

    if scope.startswith("document:"):
        document = owned_document(db, scope.split(":", 1)[1], user_id, payload.chat_id)
        if document.status != "READY":
            raise HTTPException(409, "Wait for the document to finish processing before asking about it.")
    snapshot = ConversationMemory.load(db, payload.chat_id, scope, user_id=user_id, before_turn=before_turn,
                                       filters=filters)
    return Generation(snapshot, question, request_id, request_hash, replacement_id)


def _prepare_research(bind, generation: Generation, search: SearchQuery, usage: dict):
    snapshot = generation.snapshot
    document_id = snapshot.scope.split(":", 1)[1] if snapshot.scope.startswith("document:") else None
    with Session(bind=bind) as db:
        graph = create_rag_graph(db, user_id=snapshot.user_id, prepare_only=True)
        filters = RetrievalFilters.model_validate(snapshot.retrieval_filters) if snapshot.retrieval_filters else None
        state = RAGService.initial_state(generation.question, document_id, snapshot.chat_id,
                                         None, None, snapshot.messages, filters)
        state.update(retrieval_question=search.text, query_ambiguous=search.ambiguous, rewrite_token_usage=usage)
        return graph.invoke(state)


async def _rewrite_question(generation: Generation):
    question = generation.question
    if generation.snapshot.messages:
        try:
            prompt = rewrite_prompt(question, generation.snapshot.messages)
            response = await llm.get_llm(temperature=0.0).ainvoke(prompt)
            rewritten, usage = llm.parse_llm_response(response)
            return parse_rewrite(question, rewritten), usage
        except Exception:
            # A failed rewrite can still retrieve evidence for the original question.
            pass
        return SearchQuery(question), {}
    return without_history(question), {}


def _save(bind, generation: Generation, answer, citations, usage, status):
    snapshot = generation.snapshot
    with Session(bind=bind, expire_on_commit=False) as db:
        turn = ConversationMemory.save(db, snapshot, generation.question, answer, citations, usage, status,
                                       request_id=generation.request_id, request_hash=generation.request_hash,
                                       replacement_id=generation.replacement_id)
        result = exchange(turn, snapshot.revision + 1)
        if snapshot.scope != "general":
            RAGService.log_audit(db, str(uuid4()), generation.question, answer, usage, status,
                                 snapshot.user_id, snapshot.chat_id)
        return result


def _event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=True)}\n\n"


async def generation_events(bind, generation: Generation | dict):
    yield _event("start", {})
    if isinstance(generation, dict):
        yield _event("done", generation)
        return

    try:
        async with aclosing(_generate(bind, generation)) as events:
            async for event in events:
                yield event
    except TimeoutError:
        yield _event("error", {"message": "Generation timed out. Please retry.", "retryable": True})
    except ConversationConflict:
        yield _event("error", {"message": "Conversation changed. Retry to check for a saved answer, or reload it.",
                               "retryable": True})
    except SQLAlchemyError:
        yield _event("error", {"message": "Chat storage is unavailable. Please retry.", "retryable": True})
    except Exception as exc:
        logger.warning("Chat stream %s failed (%s)", generation.request_id, type(exc).__name__)
        yield _event("error", {"message": "Alex could not finish the answer. Please retry.", "retryable": True})


async def _generate(bind, generation: Generation):
    snapshot = generation.snapshot
    status, citations = "SUCCESS", []
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    if snapshot.scope == "general":
        prompt = llm.general_prompt(generation.question, snapshot.messages)
    else:
        retrieval_question, rewrite_usage = await _rewrite_question(generation)
        research = await asyncio.to_thread(_prepare_research, bind, generation, retrieval_question, rewrite_usage)
        status = research["status"] if research["status"] in {"NO_CONTEXT", "CLARIFICATION"} else "SUCCESS"
        citations = research["citations"]
        usage.update(research["rewrite_token_usage"])
        prompt = research.get("prompt")

    if status in {"NO_CONTEXT", "CLARIFICATION"}:
        answer = research["answer"]
        yield _event("delta", {"text": answer})
    else:
        tokens = []
        received_text = False
        sanitizer = CitationStream(citations) if snapshot.scope != "general" else None
        async with aclosing(llm.get_llm(temperature=0.0).astream(prompt)) as stream:
            async for chunk in stream:
                value = chunk.text
                delta = value if isinstance(value, str) else value()
                if "\x00" in delta:
                    raise ValueError("Model returned no usable answer.")
                received_text = received_text or bool(delta.strip())
                if sanitizer:
                    delta = sanitizer.push(delta)
                if delta:
                    tokens.append(delta)
                    yield _event("delta", {"text": delta})
                _, counts = llm.parse_llm_response(chunk)
                for key in usage:
                    usage[key] += counts[key]
        if not received_text:
            raise ValueError("Model returned no usable answer.")
        if sanitizer:
            tail = sanitizer.push("", final=True)
            if tail:
                tokens.append(tail)
                yield _event("delta", {"text": tail})
        answer = "".join(tokens).strip()
        if sanitizer:
            answer, citations, status = sanitizer.finalize(answer)

    result = await asyncio.to_thread(_save, bind, generation, answer, citations, usage, status)
    yield _event("done", result)


async def with_heartbeats(events):
    """Keep proxies open during retrieval or model pauses and close upstream on disconnect."""
    queue = asyncio.Queue(maxsize=1)

    async def produce():
        try:
            async with asyncio.timeout(settings.CHAT_STREAM_TIMEOUT_SECONDS):
                async with aclosing(events):
                    async for event in events:
                        await queue.put(event)
        except TimeoutError:
            detail = {"message": "Generation timed out. Retry to check for a saved answer.", "retryable": True}
            await queue.put(_event("error", detail))
        await queue.put(None)

    producer = asyncio.create_task(produce())
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=10)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if event is None:
                break
            yield event
    finally:
        producer.cancel()
        with CancelScope(shield=True):
            await asyncio.gather(producer, return_exceptions=True)
