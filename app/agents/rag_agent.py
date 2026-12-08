from typing import TypedDict, List, Dict, Any, Optional, Union
from sqlalchemy.orm import Session
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import StateGraph, END
from app.services.rag_service import RAGService, INSUFFICIENT_CONTEXT_MESSAGE, HISTORY_RULES
from app.services.grounding import CLARIFICATION_MESSAGE, validate_answer
from app.services.retrieval_types import RetrievalFilters


class RAGState(TypedDict):
    question: str
    history: List[BaseMessage]
    retrieval_question: str
    query_ambiguous: bool
    filters: RetrievalFilters | None
    workspace_id: str | None
    rewrite_token_usage: Dict[str, int]
    document_id: Optional[str]
    chat_id: Optional[str]
    top_k: int
    threshold: float
    chunks: List[Dict[str, Any]]
    context_str: str
    prompt: Union[str, List[BaseMessage]]
    answer: str
    citations: List[Dict[str, Any]]
    token_usage: Dict[str, int]
    status: str
    error: Optional[str]


def create_rag_graph(db: Session, llm=None, *, user_id: str, prepare_only: bool = False):
    """
    Creates and compiles a simple, maintainable LangGraph workflow for Document RAG:

    START
      ↓
    contextualize_question → retrieve_context
      ↓
    check_context
      ├── no_context  → insufficient_context → END
      └── has_context → prepare_answer → generate_answer → END
    """

    def contextualize_question_node(state: RAGState) -> Dict[str, Any]:
        question, usage = RAGService.contextualize_question(state["question"], state.get("history", []), llm=llm)
        return {"retrieval_question": question.text, "query_ambiguous": question.ambiguous,
                "rewrite_token_usage": usage}

    def retrieve_context_node(state: RAGState) -> Dict[str, Any]:
        if state.get("query_ambiguous"):
            db.commit()
            return {"chunks": []}
        chunks = RAGService.retrieve_context(
            db=db,
            question=state.get("retrieval_question", state["question"]),
            document_id=state.get("document_id"),
            chat_id=None if state.get("workspace_id") and not state.get("document_id") else state.get("chat_id"),
            top_k=state.get("top_k"),
            threshold=state.get("threshold"),
            user_id=user_id, original_question=state["question"], filters=state.get("filters"),
            **({"workspace_id": state["workspace_id"]} if state.get("workspace_id") else {}),
        )
        # Retrieval returns plain dictionaries; release its connection before Gemini.
        db.commit()
        return {"chunks": chunks}

    def check_context_condition(state: RAGState) -> str:
        chunks = state.get("chunks", [])
        if not chunks:
            return "no_context"
        return "has_context"

    def insufficient_context_node(state: RAGState) -> Dict[str, Any]:
        ambiguous = state.get("query_ambiguous")
        return {
            "answer": CLARIFICATION_MESSAGE if ambiguous else INSUFFICIENT_CONTEXT_MESSAGE,
            "citations": [],
            "status": "CLARIFICATION" if ambiguous else "NO_CONTEXT",
            "token_usage": state.get("rewrite_token_usage", {})
        }

    def prepare_answer_node(state: RAGState) -> Dict[str, Any]:
        chunks = state["chunks"]
        context_str = RAGService.build_context(chunks)
        prompt = [SystemMessage(content=HISTORY_RULES),
                  HumanMessage(content=RAGService.build_prompt(state["question"], context_str,
                                                               state.get("retrieval_question")))]
        return {"context_str": context_str, "prompt": prompt, "citations": RAGService.build_citations(chunks)}

    def generate_answer_node(state: RAGState) -> Dict[str, Any]:
        answer, token_usage = RAGService.generate_answer(state["prompt"], llm=llm)
        rewrite_usage = state.get("rewrite_token_usage", {})
        token_usage = {key: token_usage.get(key, 0) + rewrite_usage.get(key, 0)
                       for key in ("prompt_tokens", "completion_tokens", "total_tokens")}
        if RAGService.is_generation_error(answer):
            citations, status = [], "ERROR"
        else:
            answer, citations, status = validate_answer(answer, state["citations"])
        return {
            "answer": answer,
            "token_usage": token_usage,
            "status": status,
            "citations": citations,
        }

    workflow = StateGraph(RAGState)

    # Add workflow nodes
    if not prepare_only:
        workflow.add_node("contextualize_question", contextualize_question_node)
    workflow.add_node("retrieve_context", retrieve_context_node)
    workflow.add_node("insufficient_context", insufficient_context_node)
    workflow.add_node("prepare_answer", prepare_answer_node)
    if not prepare_only:
        workflow.add_node("generate_answer", generate_answer_node)

    # Entry point
    if prepare_only:
        workflow.set_entry_point("retrieve_context")
    else:
        workflow.set_entry_point("contextualize_question")
        workflow.add_edge("contextualize_question", "retrieve_context")

    # Conditional branching based on context availability
    workflow.add_conditional_edges(
        "retrieve_context",
        check_context_condition,
        {
            "no_context": "insufficient_context",
            "has_context": "prepare_answer"
        }
    )

    workflow.add_edge("insufficient_context", END)
    if prepare_only:
        workflow.add_edge("prepare_answer", END)
    else:
        workflow.add_edge("prepare_answer", "generate_answer")
        workflow.add_edge("generate_answer", END)

    return workflow.compile()
