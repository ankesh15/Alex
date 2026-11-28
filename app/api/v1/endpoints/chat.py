from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError
from app.core.llm import general_prompt
from app.services.conversation_memory import ConversationMemory, ConversationConflict
from app.api.dependencies import get_db
from app.core.auth import AuthContext, get_current_user
from app.core.auth import throttle_operation
from app.config import settings
from app.core.telemetry import model_usage
from app.services.authorization import owned_document
from app.api.schemas import (
    ChatRequest,
    ChatResponse,
    ChatStreamRequest,
    GeneralChatRequest,
    GeneralChatResponse
)
from app.services.rag_service import RAGService
from app.services.chat_stream import generation_events, prepare, with_heartbeats

router = APIRouter()


@router.post("/stream", response_class=StreamingResponse)
def stream_chat(request: ChatStreamRequest, db: Session = Depends(get_db),
                user: AuthContext = Depends(get_current_user)):
    generation = prepare(db, request, user.user_id)
    if not isinstance(generation, dict):
        throttle_operation(db, user.user_id, "chat", settings.CHAT_REQUESTS_PER_MINUTE)
    bind = db.get_bind()
    db.commit()
    return StreamingResponse(with_heartbeats(generation_events(bind, generation)), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"})


@router.post("", response_model=ChatResponse, status_code=status.HTTP_200_OK)
def chat_with_documents(
    request: ChatRequest,
    db: Session = Depends(get_db),
    user: AuthContext = Depends(get_current_user)
):
    """
    RAG Chat endpoint for querying uploaded documents.
    Retrieves grounded context, invokes Gemini via LangGraph, and returns
    a synthesized answer with structured citations.
    """
    if not request.question or not request.question.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question cannot be empty or whitespace."
        )

    try:
        throttle_operation(db, user.user_id, "chat", settings.CHAT_REQUESTS_PER_MINUTE)
        if request.document_id:
            owned_document(db, request.document_id, user.user_id, request.chat_id)
        result = RAGService.run_rag(
            db=db,
            question=request.question.strip(),
            document_id=request.document_id,
            chat_id=request.chat_id,
            top_k=request.top_k,
            user_id=user.user_id, filters=request.retrieval_filters,
        )
    except ConversationConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Chat storage is unavailable. Please try again.") from exc

    return ChatResponse(
        answer=result["answer"],
        citations=result["citations"],
        task_id=result["task_id"],
        token_usage=result.get("token_usage")
    )


@router.post("/general", response_model=GeneralChatResponse, status_code=status.HTTP_200_OK)
def general_chat(request: GeneralChatRequest, db: Session = Depends(get_db),
                 user: AuthContext = Depends(get_current_user)):
    """
    General chat endpoint for non-document questions.
    Invokes Gemini without retrieval. A chat ID opts into persistent scoped memory.
    """
    if not request.question or not request.question.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question cannot be empty or whitespace."
        )

    try:
        throttle_operation(db, user.user_id, "chat", settings.CHAT_REQUESTS_PER_MINUTE)
        snapshot = ConversationMemory.load(db, request.chat_id, "general", user_id=user.user_id) if request.chat_id else None
        prompt = general_prompt(request.question.strip(), snapshot.messages if snapshot else ())
        answer, token_usage = RAGService.generate_answer(prompt)
        model_usage(token_usage)
        if snapshot:
            ConversationMemory.save(
                db, snapshot, request.question.strip(), answer, [], token_usage,
                "ERROR" if RAGService.is_generation_error(answer) else "SUCCESS",
            )
    except ConversationConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Chat storage is unavailable. Please try again.") from exc
    return GeneralChatResponse(
        answer=answer,
        token_usage=token_usage
    )


@router.get("/{chat_id}/history")
def conversation_history(chat_id: str, before_turn: int | None = None,
                         limit: int = 50, db: Session = Depends(get_db),
                         user: AuthContext = Depends(get_current_user)):
    """Backward-compatible turn view over the same persisted message history."""
    if not 1 <= limit <= 100 or (before_turn is not None and before_turn < 1):
        raise HTTPException(status_code=422, detail="Invalid history pagination.")
    from app.services.conversation_service import ConversationService
    return ConversationService.history(db, user.user_id, chat_id, limit, before_turn)
