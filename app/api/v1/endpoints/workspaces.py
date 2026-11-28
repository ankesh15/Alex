from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field, field_validator
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, defer

from app.api.dependencies import get_db
from app.api.schemas import ConversationRename, DocumentResponse
from app.core.auth import AuthContext, get_current_user, throttle_operation
from app.config import settings
from app.models.conversation import Conversation, ConversationTurn
from app.models.document import Document
from app.models.workspace import ResearchWorkspace, WorkspaceConversation, WorkspaceNote
from app.services.authorization import owned_workspace, workspace_chat_ids, documents_in_active_conversations
from app.services.conversation_service import ConversationService
from app.services.document_storage import cleanup_document_files
from app.services.document_processor import PdfPreviewBusy
from app.services.document_sandbox import render_report

router = APIRouter()
REPORT_SCOPES = ("deep", "deep:web")


class NoteInput(ConversationRename):
    body: str = Field(max_length=12000)

    @field_validator("body")
    @classmethod
    def clean_body(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("Notes cannot contain NUL characters.")
        return value


def report_rows(db, workspace_id, user_id):
    return (db.query(ConversationTurn).join(Conversation, Conversation.id == ConversationTurn.conversation_id)
            .filter(ConversationTurn.user_id == user_id, Conversation.user_id == user_id,
                    Conversation.deleted_at.is_(None), ConversationTurn.scope.in_(REPORT_SCOPES),
                    ConversationTurn.status == "SUCCESS",
                    Conversation.id.in_(workspace_chat_ids(workspace_id, user_id))))


def note_rows(db, workspace_id, user_id):
    return db.query(WorkspaceNote).filter_by(workspace_id=workspace_id, user_id=user_id)


def item(row):
    return {"id": row.id, "title": row.title}


def note_item(row):
    return {**item(row), "body": row.body, "created_at": row.created_at}


@router.get("")
def list_workspaces(db: Session = Depends(get_db), user: AuthContext = Depends(get_current_user)):
    rows = (db.query(ResearchWorkspace).filter_by(user_id=user.user_id, deleted_at=None)
            .order_by(ResearchWorkspace.created_at.desc(), ResearchWorkspace.id).all())
    return [item(row) for row in rows]


@router.get("/cleanup")
def pending_workspace_cleanup(db: Session = Depends(get_db), user: AuthContext = Depends(get_current_user)):
    pending = (select(Document.id).join(WorkspaceConversation,
                 (WorkspaceConversation.chat_id == Document.chat_id)
                 & (WorkspaceConversation.user_id == Document.user_id))
               .where(WorkspaceConversation.workspace_id == ResearchWorkspace.id,
                      WorkspaceConversation.user_id == user.user_id, Document.status == "DELETING").exists())
    rows = (db.query(ResearchWorkspace.id)
            .filter(ResearchWorkspace.user_id == user.user_id, ResearchWorkspace.deleted_at.is_not(None), pending)
            .order_by(ResearchWorkspace.deleted_at, ResearchWorkspace.id))
    return [row.id for row in rows]


@router.post("", status_code=201)
def create_workspace(payload: ConversationRename, db: Session = Depends(get_db),
                     user: AuthContext = Depends(get_current_user)):
    row = ResearchWorkspace(user_id=user.user_id, title=payload.title)
    db.add(row)
    db.flush()
    result = item(row)
    db.commit()
    return result


@router.patch("/{workspace_id}")
def rename_workspace(workspace_id: UUID, payload: ConversationRename, db: Session = Depends(get_db),
                     user: AuthContext = Depends(get_current_user)):
    row = owned_workspace(db, str(workspace_id), user.user_id, lock=True)
    row.title = payload.title
    result = item(row)
    db.commit()
    return result


@router.delete("/{workspace_id}")
def delete_workspace(workspace_id: UUID, db: Session = Depends(get_db), user: AuthContext = Depends(get_current_user)):
    identifier = str(workspace_id)
    workspace = owned_workspace(db, identifier, user.user_id, include_deleted=True, lock=True)
    chats = db.query(WorkspaceConversation.chat_id).filter_by(workspace_id=identifier, user_id=user.user_id)
    if workspace.deleted_at is None:
        for (chat_id,) in chats.order_by(WorkspaceConversation.chat_id):
            ConversationService.stage_deletion(db, user.user_id, chat_id)
        note_rows(db, identifier, user.user_id).delete(synchronize_session=False)
        workspace.title = "Deleted workspace"
        workspace.deleted_at = datetime.now(timezone.utc)
        db.commit()
    pending = cleanup_document_files(db, db.query(Document).filter(Document.user_id == user.user_id,
                                                                   Document.chat_id.in_(chats.statement)))
    return {"id": identifier, "cleanup_pending": pending}


@router.get("/{workspace_id}/documents", response_model=list[DocumentResponse])
def list_workspace_documents(workspace_id: UUID, db: Session = Depends(get_db),
                             user: AuthContext = Depends(get_current_user)):
    identifier = str(workspace_id)
    owned_workspace(db, identifier, user.user_id)
    return (db.query(Document).options(defer(Document.extracted_text))
            .filter(Document.user_id == user.user_id, Document.chat_id.in_(workspace_chat_ids(identifier, user.user_id)),
                    documents_in_active_conversations(user.user_id), Document.status != "DELETING")
            .order_by(Document.created_at.desc()).all())


@router.get("/{workspace_id}/notes")
def list_notes(workspace_id: UUID, db: Session = Depends(get_db), user: AuthContext = Depends(get_current_user)):
    identifier = str(workspace_id)
    owned_workspace(db, identifier, user.user_id)
    rows = note_rows(db, identifier, user.user_id).order_by(WorkspaceNote.created_at.desc(), WorkspaceNote.id)
    return [note_item(row) for row in rows]


@router.post("/{workspace_id}/notes", status_code=201)
def create_note(workspace_id: UUID, payload: NoteInput, db: Session = Depends(get_db),
                user: AuthContext = Depends(get_current_user)):
    identifier = str(workspace_id)
    owned_workspace(db, identifier, user.user_id, lock=True)
    note = WorkspaceNote(workspace_id=identifier, user_id=user.user_id, title=payload.title, body=payload.body)
    db.add(note)
    db.flush()
    result = note_item(note)
    db.commit()
    return result


@router.patch("/{workspace_id}/notes/{note_id}")
def update_note(workspace_id: UUID, note_id: UUID, payload: NoteInput, db: Session = Depends(get_db),
                user: AuthContext = Depends(get_current_user)):
    identifier = str(workspace_id)
    owned_workspace(db, identifier, user.user_id, lock=True)
    note = note_rows(db, identifier, user.user_id).filter_by(id=str(note_id)).first()
    if note is None:
        raise HTTPException(404, "Note not found.")
    note.title, note.body = payload.title, payload.body
    result = note_item(note)
    db.commit()
    return result


@router.delete("/{workspace_id}/notes/{note_id}", status_code=204)
def delete_note(workspace_id: UUID, note_id: UUID, db: Session = Depends(get_db),
                user: AuthContext = Depends(get_current_user)):
    identifier = str(workspace_id)
    owned_workspace(db, identifier, user.user_id, lock=True)
    if not note_rows(db, identifier, user.user_id).filter_by(id=str(note_id)).delete():
        raise HTTPException(404, "Note not found.")
    db.commit()
    return Response(status_code=204)


@router.get("/{workspace_id}/reports")
def list_reports(workspace_id: UUID, before: UUID | None = None, limit: int = Query(100, ge=1, le=100),
                 db: Session = Depends(get_db), user: AuthContext = Depends(get_current_user)):
    identifier = str(workspace_id)
    owned_workspace(db, identifier, user.user_id)
    reports = report_rows(db, identifier, user.user_id)
    if before:
        previous = reports.filter(ConversationTurn.id == str(before)).with_entities(
            ConversationTurn.created_at, ConversationTurn.id,
        ).first()
        if previous is None:
            raise HTTPException(404, "Report page is unavailable. Refresh the workspace.")
        rows_before = or_(ConversationTurn.created_at < previous.created_at,
                          and_(ConversationTurn.created_at == previous.created_at, ConversationTurn.id > previous.id))
        reports = reports.filter(rows_before)
    rows = reports.with_entities(
        ConversationTurn.id, ConversationTurn.question, ConversationTurn.created_at, ConversationTurn.conversation_id,
    ).order_by(ConversationTurn.created_at.desc(), ConversationTurn.id).limit(limit)
    return [{"id": row.id, "title": row.question[:120], "created_at": row.created_at,
             "chat_id": row.conversation_id} for row in rows]


@router.get("/{workspace_id}/reports/{report_id}")
def export_report(workspace_id: UUID, report_id: UUID, format: str,
                  db: Session = Depends(get_db), user: AuthContext = Depends(get_current_user)):
    identifier = str(workspace_id)
    owned_workspace(db, identifier, user.user_id)
    report = report_rows(db, identifier, user.user_id).filter(ConversationTurn.id == str(report_id)).first()
    if report is None:
        raise HTTPException(404, "Report not found.")
    contents = report.answer
    db.commit()
    if format == "md":
        media = "text/markdown"
    elif format == "pdf":
        throttle_operation(db, user.user_id, "render", settings.PDF_REQUESTS_PER_MINUTE)
        try:
            contents = render_report(contents)
        except PdfPreviewBusy as exc:
            raise HTTPException(503, "PDF processing is busy. Retry export shortly.",
                                headers={"Retry-After": "1"}) from exc
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(422, "The report could not be rendered as PDF.") from exc
        media = "application/pdf"
    else:
        raise HTTPException(422, "Choose a Markdown or PDF export.")
    return Response(contents, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="alex-report.{format}"'})
