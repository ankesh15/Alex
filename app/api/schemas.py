from datetime import datetime
from typing import List, Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from app.services.retrieval_types import RetrievalFilters


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=128)
    model_config = ConfigDict(extra="forbid")

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        import re
        value = value.strip().lower()
        if not value.isascii() or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter a valid email address.")
        return value


class SignupRequest(LoginRequest):
    @field_validator("password")
    @classmethod
    def validate_password(cls, value: SecretStr) -> SecretStr:
        password = value.get_secret_value()
        if len(password) < 12 or not password.strip():
            raise ValueError("Password must contain at least 12 characters and cannot be all whitespace.")
        return value


class AuthUserResponse(BaseModel):
    id: str
    email: str


class AuthResponse(BaseModel):
    user: AuthUserResponse
    csrf_token: str
    expires_at: datetime


class TokenUsageSchema(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


# Document Management Schemas
class DocumentResponse(BaseModel):
    id: str
    chat_id: Optional[str] = None
    filename: str
    file_type: str
    file_size: int
    status: str
    processing_progress: int = 0
    index_version: int = 0
    reindex_status: str | None = None
    source_metadata: dict[str, str] | None = None
    duplicate: bool = False
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="after")
    def completed_progress(self):
        if self.status == "READY" and self.reindex_status is None:
            self.processing_progress = 100
        return self


class DocumentListResponse(BaseModel):
    documents: List[DocumentResponse]
    total: int
    max_upload_size_mb: int


class DocumentDetailResponse(DocumentResponse):
    page_count: int = 0
    preview_text: str | None = None


# Chat & RAG Schemas
class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(max_length=12000)
    document_id: Optional[str] = Field(default=None, min_length=1, max_length=36)
    chat_id: Optional[str] = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    top_k: Optional[int] = Field(default=None, ge=1, le=100)
    retrieval_filters: RetrievalFilters | None = None


class CitationSchema(BaseModel):
    document_id: str
    filename: str
    page_number: Optional[int] = None
    chunk_id: str
    relevance_score: float
    label: str | None = None
    quote: str | None = None
    section: str | None = None
    file_type: str | None = None
    index_version: int | None = None
    location: dict[str, list[list[float]]] | None = None


class ChatResponse(BaseModel):
    answer: str
    citations: List[CitationSchema] = []
    task_id: str
    token_usage: Optional[TokenUsageSchema] = None


class GeneralChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(max_length=12000)
    chat_id: Optional[str] = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class GeneralChatResponse(BaseModel):
    answer: str
    token_usage: Optional[TokenUsageSchema] = None


class ChatStreamRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chat_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    request_id: UUID
    expected_revision: int = Field(ge=0, le=2147483646)
    question: str | None = Field(default=None, max_length=12000)
    scope: Literal["general", "all", "document", "deep"] | None = None
    document_id: str | None = Field(default=None, min_length=1, max_length=36)
    include_web: bool | None = None
    regenerate_turn_id: UUID | None = None
    retrieval_filters: RetrievalFilters | None = None

    @model_validator(mode="after")
    def validate_operation(self):
        if self.regenerate_turn_id is not None:
            inputs = (self.question, self.scope, self.document_id, self.retrieval_filters, self.include_web)
            if any(value is not None for value in inputs):
                raise ValueError("Regeneration uses the stored question and scope.")
        else:
            if not self.question or not self.question.strip() or "\x00" in self.question or self.scope is None:
                raise ValueError("A nonempty question and scope are required.")
            if (self.scope == "document") != (self.document_id is not None):
                raise ValueError("Select a document only for document scope.")
            if self.scope == "general" and self.retrieval_filters is not None:
                raise ValueError("Retrieval filters require document chat.")
            if self.include_web is not None and self.scope != "deep":
                raise ValueError("Web search requires deep research.")
            if self.scope == "deep" and len(self.question) > 3500:
                raise ValueError("A research objective must be 3500 characters or fewer.")
            self.question = self.question.strip()
        return self


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    model_config = ConfigDict(extra="forbid")

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return value
        title = " ".join(value.split())
        if not title or "\x00" in title:
            raise ValueError("Provide a nonempty title without NUL characters.")
        return title


class ConversationRename(ConversationCreate):
    title: str = Field(min_length=1, max_length=120)


class WorkspaceConversationCreate(ConversationCreate):
    workspace_id: UUID | None = None


class ConversationResponse(BaseModel):
    id: str
    title: str
    revision: int
    created_at: datetime
    updated_at: datetime
