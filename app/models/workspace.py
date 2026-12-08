from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, ForeignKeyConstraint, Index, String, Text, UniqueConstraint, func

from app.core.db import Base


class ResearchWorkspace(Base):
    __tablename__ = "research_workspaces"
    __table_args__ = (UniqueConstraint("id", "user_id", name="uq_research_workspace_owner"),)

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(120), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    deleted_at = Column(DateTime(timezone=True))


class WorkspaceConversation(Base):
    __tablename__ = "workspace_conversations"
    __table_args__ = (
        ForeignKeyConstraint(["workspace_id", "user_id"], ["research_workspaces.id", "research_workspaces.user_id"],
                             name="fk_workspace_chat_workspace_owner", ondelete="CASCADE"),
        ForeignKeyConstraint(["chat_id", "user_id"], ["conversations.id", "conversations.user_id"],
                             name="fk_workspace_chat_conversation_owner", ondelete="CASCADE"),
        Index("ix_workspace_conversations_owner_workspace", "user_id", "workspace_id"),
    )

    chat_id = Column(String(64), primary_key=True)
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(36), nullable=False)


class WorkspaceNote(Base):
    __tablename__ = "workspace_notes"
    __table_args__ = (
        ForeignKeyConstraint(["workspace_id", "user_id"], ["research_workspaces.id", "research_workspaces.user_id"],
                             name="fk_workspace_note_owner", ondelete="CASCADE"),
        Index("ix_workspace_notes_owner_workspace", "user_id", "workspace_id"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(36), nullable=False)
    title = Column(String(120), nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
