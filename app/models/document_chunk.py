import uuid
import datetime
from sqlalchemy import Column, String, Text, Integer, DateTime, ForeignKey, Index, JSON, func, literal_column
from sqlalchemy.orm import relationship
from pgvector.sqlalchemy import Vector
from app.core.db import Base
from app.config import settings


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()), index=True)
    document_id = Column(
        String(36),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    page_number = Column(Integer, nullable=True)
    section = Column(String(1024), nullable=True)
    location = Column(JSON, nullable=True)
    index_version = Column(Integer, nullable=False, default=0, server_default="0")
    embedding = Column(Vector(settings.EMBEDDING_DIMENSION), nullable=True)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.datetime.now(datetime.timezone.utc))

    document = relationship("Document", back_populates="chunks")


def chunk_search_vector():
    config, blank = literal_column("'english'::regconfig"), literal_column("''")
    headings = func.setweight(
        func.to_tsvector(config, func.coalesce(DocumentChunk.section, blank)), literal_column("'A'"),
    )
    body = func.setweight(func.to_tsvector(config, func.coalesce(DocumentChunk.content, blank)), literal_column("'B'"))
    return headings.op("||")(body)


DocumentChunk.__table__.append_constraint(
    Index("ix_document_chunks_fts", chunk_search_vector(), postgresql_using="gin").ddl_if(dialect="postgresql")
)
