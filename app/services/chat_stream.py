import asyncio
import hashlib
import json
import logging
from contextlib import aclosing, nullcontext
from dataclasses import dataclass
from uuid import uuid4

from anyio import CancelScope
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agents.rag_agent import create_rag_graph
from app.agents.research_agent import (
    IncompleteResearchReport, ResearchBudget, ResearchTools, create_supervisor, finish_report, report_body,
    RESEARCH_NO_EVIDENCE,
)
from app.api.schemas import ChatStreamRequest
from app.config import settings
from app.core import llm
from app.core.model_provider import model_capabilities
from app.core.telemetry import metrics, model_usage
from app.core.auth import utc
from app.models.conversation import ConversationTurn
from app.services.authorization import conversation_workspace, owned_conversation, owned_document
from app.services.conversation_memory import ConversationConflict, ConversationMemory, MemorySnapshot
from app.services.rag_service import RAGService
from app.services.grounding import CitationStream
from app.services.query_processing import SearchQuery, parse_rewrite, rewrite_prompt, without_history
from app.services.retrieval_types import RetrievalFilters
from app.services.web_research import web_provider

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Generation:
    snapshot: MemorySnapshot
    question: str
    request_id: str
    request_hash: str
    replacement_id: str | None
    workspace_id: str | None = None


def exchange(turn: ConversationTurn, revision: int) -> dict:
    common = {"turn_id": turn.id, "turn_number": turn.turn_number, "scope": turn.scope,
              "created_at": utc(turn.created_at).isoformat()}
    return {"revision": revision, "messages": [
        {**common, "id": f"{turn.id}:user", "role": "user", "content": turn.question},
        {**common, "id": f"{turn.id}:assistant", "role": "assistant", "content": turn.answer,
         "answer_version": turn.stream_request_id, "citations": turn.citations, "tokenUsage": turn.token_usage},
    ]}


def prepare(db: Session, payload: ChatStreamRequest, user_id: str) -> Generation | dict:
    conversation = owned_conversation(db, payload.chat_id, user_id)
    request_id = str(payload.request_id)
    excluded = {key for key in ("retrieval_filters", "include_web") if getattr(payload, key) is None}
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
        if scope == "deep" and payload.include_web:
            scope = "deep:web"
        filters = payload.retrieval_filters.canonical() if payload.retrieval_filters else None

    workspace_id = None
    if scope in {"all", "deep", "deep:web"}:
        workspace_id = conversation_workspace(db, payload.chat_id, user_id)
        if not workspace_id and scope != "all":
            raise HTTPException(409, "Create or select a research workspace to save deep research reports.")
    capabilities = model_capabilities()
    if not capabilities.streaming:
        raise HTTPException(503, "The configured provider does not support streamed chat.")
    if scope.startswith("deep") and not capabilities.output_limit:
        raise HTTPException(503, "Deep research requires a provider with a configurable output limit.")
    if scope.startswith("document:"):
        document = owned_document(db, scope.split(":", 1)[1], user_id, payload.chat_id)
        if document.status != "READY":
            raise HTTPException(409, "Wait for the document to finish processing before asking about it.")
    snapshot = ConversationMemory.load(db, payload.chat_id, scope, user_id=user_id, before_turn=before_turn,
                                       filters=filters)
    return Generation(snapshot, question, request_id, request_hash, replacement_id, workspace_id)


def _prepare_research(bind, generation: Generation, search: SearchQuery, usage: dict):
    snapshot = generation.snapshot
    document_id = snapshot.scope.split(":", 1)[1] if snapshot.scope.startswith("document:") else None
    with Session(bind=bind) as db:
        graph = create_rag_graph(db, user_id=snapshot.user_id, prepare_only=True)
        filters = RetrievalFilters.model_validate(snapshot.retrieval_filters) if snapshot.retrieval_filters else None
        state = RAGService.initial_state(generation.question, document_id, snapshot.chat_id,
                                         None, None, snapshot.messages, filters)
        state.update(retrieval_question=search.text, query_ambiguous=search.ambiguous, rewrite_token_usage=usage,
                     workspace_id=generation.workspace_id)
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


def _retrieve_workspace(bind, generation: Generation, question):
    snapshot = generation.snapshot
    filters = RetrievalFilters.model_validate(snapshot.retrieval_filters) if snapshot.retrieval_filters else None
    with Session(bind=bind) as db:
        if db.get_bind().dialect.name == "postgresql":
            db.connection().exec_driver_sql("SET LOCAL statement_timeout = '8s'")
        return RAGService.retrieve_context(db, question, top_k=3, user_id=snapshot.user_id,
                                           workspace_id=generation.workspace_id, filters=filters)


def _supervisor(bind, generation):
    snapshot = generation.snapshot

    async def document():
        search, usage = await _rewrite_question(generation)
        result = await asyncio.to_thread(_prepare_research, bind, generation, search, usage)
        return {**result, "usage": result["rewrite_token_usage"]}

    async def retrieve(question):
        async with asyncio.timeout(12):
            return await asyncio.to_thread(_retrieve_workspace, bind, generation, question)

    tools = ResearchTools(
        general=lambda: llm.general_prompt(generation.question, snapshot.messages),
        document_chat=document, retrieve_documents=retrieve, web=web_provider(),
    )
    return create_supervisor(tools, ResearchBudget())


RESEARCH_PROGRESS = {
    "plan": ("planning", "Research plan prepared"),
    "document_research": ("documents", "Workspace documents checked"),
    "web_research": ("web", "Public web results checked"),
    "verify": ("verification", "Evidence and gaps reviewed"),
    "revise": ("follow_up", "Checking unanswered questions"),
    "synthesize": ("report", "Writing the research report"),
}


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
        else:
            model_usage(usage)
        return result


def _event(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=True)}\n\n"


async def generation_events(bind, generation: Generation | dict):
    yield _event("start", {})
    if isinstance(generation, dict):
        yield _event("done", generation)
        return

    try:
        timeout = (asyncio.timeout(settings.RESEARCH_TIMEOUT_SECONDS)
                   if generation.snapshot.scope.startswith("deep") else nullcontext())
        async with timeout, aclosing(_generate(bind, generation)) as events:
            async for event in events:
                yield event
    except TimeoutError:
        metrics.increment("alex_stream_failures_total", cause="timeout")
        yield _event("error", {"message": "Generation timed out. Please retry.", "retryable": True})
    except ConversationConflict:
        metrics.increment("alex_stream_failures_total", cause="revision_conflict")
        yield _event("error", {"message": "Conversation changed. Retry to check for a saved answer, or reload it.",
                               "retryable": True})
    except IncompleteResearchReport:
        metrics.increment("alex_stream_failures_total", cause="incomplete_report")
        yield _event("error", {"message": "The model stopped before completing the report. Try a narrower objective.",
                               "retryable": True})
    except SQLAlchemyError:
        metrics.increment("alex_stream_failures_total", cause="database")
        yield _event("error", {"message": "Chat storage is unavailable. Please retry.", "retryable": True})
    except Exception as exc:
        metrics.increment("alex_stream_failures_total", cause="upstream")
        logger.warning("Chat stream %s failed (%s)", generation.request_id, type(exc).__name__)
        yield _event("error", {"message": "Alex could not finish the answer. Please retry.", "retryable": True})


async def _generate(bind, generation: Generation):
    snapshot = generation.snapshot
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    deep = snapshot.scope.startswith("deep")
    mode = "deep" if deep else "general" if snapshot.scope == "general" else "document"
    state = {}
    graph = _supervisor(bind, generation)
    if deep:
        yield _event("progress", {"stage": "planning", "message": "Preparing the research plan",
                                   "sources": 0, "warnings": []})
    initial = {"mode": mode, "objective": generation.question, "include_web": snapshot.scope == "deep:web"}
    run = graph.astream(initial, config={"recursion_limit": 32}, stream_mode="updates")
    async with aclosing(run):
        async for update in run:
            for node, delta in update.items():
                state.update(delta or {})
                if deep and node in RESEARCH_PROGRESS:
                    stage, message = RESEARCH_PROGRESS[node]
                    if node == "synthesize" and state.get("status") == "NO_CONTEXT":
                        message = "Research ended without sufficient evidence"
                    yield _event("progress", {"stage": stage, "message": message,
                                              "sources": len(state.get("evidence", [])),
                                              "warnings": state.get("warnings", [])})
    status, citations = state.get("status"), state.get("citations", [])
    usage.update(state.get("usage", {}))

    if status in {"NO_CONTEXT", "CLARIFICATION"}:
        answer = state["answer"]
        if not deep:
            yield _event("delta", {"text": answer})
    else:
        tokens = []
        received_text = False
        total_chars = 0
        sanitizer = CitationStream(citations) if snapshot.scope != "general" else None
        output_limit = state["output_tokens"] if deep else settings.CHAT_MAX_OUTPUT_TOKENS
        model = llm.get_llm(temperature=0.0, max_tokens=output_limit)
        async with aclosing(model.astream(state["prompt"])) as stream:
            async for chunk in stream:
                if deep and str(chunk.response_metadata.get("finish_reason", "")).upper() in {
                    "LENGTH", "MAX_TOKENS", "MAX_OUTPUT_TOKENS", "CONTENT_FILTER", "SAFETY",
                }:
                    raise IncompleteResearchReport
                value = chunk.text
                delta = value if isinstance(value, str) else value()
                if "\x00" in delta:
                    raise ValueError("Model returned no usable answer.")
                total_chars += len(delta)
                if total_chars > output_limit * 12:
                    raise ValueError("The model response exceeded its output limit.")
                received_text = received_text or bool(delta.strip())
                if sanitizer:
                    delta = sanitizer.push(delta)
                if delta:
                    tokens.append(delta)
                    if not deep:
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
                if not deep:
                    yield _event("delta", {"text": tail})
        answer = "".join(tokens).strip()
        if sanitizer:
            answer, citations, status = sanitizer.finalize(report_body(answer) if deep else answer)
        else:
            status = "SUCCESS"
        if deep:
            if usage["total_tokens"] > settings.RESEARCH_TOKEN_BUDGET:
                raise ValueError("The provider exceeded the research token budget.")
            answer = finish_report(answer, citations) if status == "SUCCESS" else RESEARCH_NO_EVIDENCE

    result = await asyncio.to_thread(_save, bind, generation, answer, citations, usage, status)
    if deep:
        yield _event("delta", {"text": answer})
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
            metrics.increment("alex_stream_failures_total", cause="timeout")
            detail = {"message": "Generation timed out. Retry to check for a saved answer.", "retryable": True}
            await queue.put(_event("error", detail))
        except asyncio.CancelledError:
            metrics.increment("alex_stream_failures_total", cause="cancelled")
            raise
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
