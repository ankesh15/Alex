import uuid
import datetime
from sqlalchemy import Column, String, Text, Integer, DateTime, ForeignKey, ForeignKeyConstraint, Index, JSON, func, text
from sqlalchemy.orm import relationship
from app.core.db import Base


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        ForeignKeyConstraint(["chat_id", "user_id"], ["conversations.id", "conversations.user_id"],
                             name="fk_document_conversation_owner"),
        Index("uq_documents_owner_content", "user_id", func.coalesce(text("chat_id"), ""), "content_sha256",
              unique=True, postgresql_where=text("content_sha256 IS NOT NULL AND status <> 'DELETING'"),
              sqlite_where=text("content_sha256 IS NOT NULL AND status <> 'DELETING'")),
        Index("ix_documents_ready_owner_chat", "user_id", "chat_id", "id",
              postgresql_where=text("status = 'READY'")).ddl_if(dialect="postgresql"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()), index=True)
    chat_id = Column(String(64), nullable=True, index=True)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False)
    file_type = Column(String(10), nullable=False, index=True)
    file_size = Column(Integer, nullable=False)
    status = Column(String(20), default="PROCESSING", index=True)
    error_message = Column(Text, nullable=True)
    content_sha256 = Column(String(64), nullable=True)
    processing_progress = Column(Integer, nullable=False, default=0, server_default="0")
    processing_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    processing_lease = Column(String(36), nullable=True)
    processing_lease_until = Column(DateTime(timezone=True), nullable=True)
    index_version = Column(Integer, nullable=False, default=0, server_default="0")
    index_fingerprint = Column(String(64), nullable=True)
    index_model = Column(String(255), nullable=True)
    source_metadata = Column(JSON, nullable=True)
    reindex_status = Column(String(20), nullable=True)

    # JSON-encoded array of extracted pages: [{"text": "...", "page_number": int|None}]
    extracted_text = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.datetime.now(datetime.timezone.utc),
        onupdate=lambda: datetime.datetime.now(datetime.timezone.utc)
    )

    # Cascading relationship to DocumentChunk
    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")
