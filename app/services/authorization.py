"""IDs identify records; only a server-authenticated owner grants access."""
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer
from sqlalchemy import or_, select
from app.models.conversation import Conversation
from app.models.document import Document
from app.models.workspace import ResearchWorkspace, WorkspaceConversation


def owned_workspace(db: Session, workspace_id: str, user_id: str, *, lock=False, include_deleted=False):
    query = db.query(ResearchWorkspace).filter_by(id=workspace_id, user_id=user_id)
    if not include_deleted:
        query = query.filter(ResearchWorkspace.deleted_at.is_(None))
    workspace = (query.with_for_update() if lock else query).first()
    if workspace is None:
        raise HTTPException(404, "Workspace not found.")
    return workspace


def workspace_chat_ids(workspace_id: str, user_id: str):
    join_owner = ((ResearchWorkspace.id == WorkspaceConversation.workspace_id)
                  & (ResearchWorkspace.user_id == WorkspaceConversation.user_id))
    return (select(WorkspaceConversation.chat_id).join(ResearchWorkspace, join_owner)
            .where(WorkspaceConversation.workspace_id == workspace_id,
                   WorkspaceConversation.user_id == user_id, ResearchWorkspace.deleted_at.is_(None)))


def conversation_workspace(db: Session, chat_id: str, user_id: str) -> str | None:
    workspace = db.query(WorkspaceConversation.workspace_id).filter_by(chat_id=chat_id, user_id=user_id).scalar()
    if workspace:
        owned_workspace(db, workspace, user_id)
    return workspace


def documents_in_active_conversations(user_id: str):
    active_ids = select(Conversation.id).where(Conversation.user_id == user_id, Conversation.deleted_at.is_(None))
    return or_(Document.chat_id.is_(None), Document.chat_id.in_(active_ids))


def personal_documents(user_id: str):
    return ~select(WorkspaceConversation.chat_id).where(
        WorkspaceConversation.chat_id == Document.chat_id, WorkspaceConversation.user_id == user_id,
    ).exists()


def owned_conversation(db: Session, chat_id: str, user_id: str, *, create: bool = False,
                       include_deleted: bool = False, lock: bool = False) -> Conversation:
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required.")
    conversation = db.get(Conversation, chat_id)
    if conversation is None and create:
        try:
            with db.begin_nested():
                db.add(Conversation(id=chat_id, user_id=user_id))
                db.flush()
        except IntegrityError:
            # Resolve a concurrent first request by verifying the committed owner.
            pass
        db.commit()
        conversation = db.get(Conversation, chat_id)
    if conversation is None or conversation.user_id != user_id:
        # Includes quarantined legacy records; never claim them from a supplied ID.
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if lock:
        # Upload finalization and deletion acquire the parent before any child writes.
        with db.no_autoflush:
            conversation = (db.query(Conversation).filter_by(id=chat_id, user_id=user_id)
                            .populate_existing().with_for_update().first())
    if conversation is None or (conversation.deleted_at is not None and not include_deleted):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return conversation


def owned_document(db: Session, document_id: str, user_id: str, chat_id: str | None = None, *,
                   include_deleting: bool = False, lock: bool = False) -> Document:
    query = (db.query(Document).options(defer(Document.extracted_text))
             .filter(Document.id == document_id, Document.user_id == user_id))
    if not include_deleting:
        query = query.filter(Document.status != "DELETING")
    if chat_id:
        query = query.filter(Document.chat_id == chat_id)
    document = query.first()
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    if document.chat_id:
        owned_conversation(db, document.chat_id, user_id, lock=lock)
    if lock:
        document = query.populate_existing().with_for_update().first()
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found.")
    return document
