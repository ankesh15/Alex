import asyncio
import json
from uuid import uuid4

import httpx
import pymupdf
import pytest
from langchain_core.messages import AIMessage, AIMessageChunk
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.agents.research_agent import ResearchBudget, ResearchTools, create_supervisor
from app.config import settings
from app.core.migrate import migrate_phase2, migrate_phase3
from app.models.conversation import Conversation
from app.models.user import User
from app.models.workspace import ResearchWorkspace, WorkspaceConversation
from app.services import web_research
from app.services.web_research import SearchResult
from test_auth import env, signup
from tests.test_memory_postgres import pg_engine  # noqa: F401

pytestmark = pytest.mark.real_auth

REPORT = """## Executive summary

The rail uses an amber fuse [S1].

## Key findings

The fuse protects the rail [S1].

## Evidence and limitations

The retrieved guide names the part [S1].

## Conclusions

Confirm the fuse against the guide [S1].

## References

- Invented bibliography [S99]"""


def create_workspace(client, title="Field research"):
    result = client.post("/api/v1/workspaces", json={"title": title})
    assert result.status_code == 201
    return result.json()["id"]


def create_chat(client, workspace_id):
    result = client.post("/api/v1/conversations", json={"workspace_id": workspace_id})
    assert result.status_code == 201
    return result.json()["id"]


def read_events(body):
    return [(lines[0][7:], json.loads(lines[1][6:])) for event in body.strip().split("\n\n")
            if (lines := event.splitlines()) and lines[0].startswith("event: ")]


def request_research(client, chat_id, **fields):
    body = {"chat_id": chat_id, "scope": "deep", "request_id": str(uuid4()), "expected_revision": 0,
            "question": "What protects the rail?", **fields}
    return client.post("/api/v1/chat/stream", json=body)


class ResearchModel:
    def __init__(self):
        self.prompts = []
        self.verifications = 0

    async def ainvoke(self, prompt):
        if "Break the user objective" in prompt[0].content:
            return AIMessage(content='{"questions":["What protects the rail?"]}')
        self.verifications += 1
        return AIMessage(content='{"gaps":[],"conflicts":[]}')

    async def astream(self, prompt):
        self.prompts.append(prompt)
        for delta in (REPORT[:60], REPORT[60:]):
            yield AIMessageChunk(content=delta)


def test_workspace_notes_chats_reports_and_exports_are_isolated(env, monkeypatch):
    from app.services.document_ingestion import process_next

    alice, _ = signup()
    bob, _ = signup("phase3-bob@example.test")
    own = create_workspace(alice)
    other = create_workspace(alice, "Other Alice workspace")
    foreign = create_workspace(bob, "Bob workspace")
    chat = create_chat(alice, own)
    library_chat = create_chat(alice, own)
    other_chat = create_chat(alice, other)
    bob_chat = create_chat(bob, foreign)

    assert bob.get(f"/api/v1/conversations?workspace_id={own}").status_code == 404
    assert bob.post("/api/v1/conversations", json={"workspace_id": own}).status_code == 404
    assert not alice.get("/api/v1/conversations").json()["conversations"]
    assert {row["id"] for row in alice.get(f"/api/v1/conversations?workspace_id={own}").json()["conversations"]} == {
        chat, library_chat,
    }

    note_path = f"/api/v1/workspaces/{own}/notes"
    assert bob.get(note_path).status_code == 404
    assert alice.post(note_path, json={"title": "Observations", "body": "Field notes"}).status_code == 201
    note = alice.get(note_path).json()[0]
    assert alice.patch(f"{note_path}/{note['id']}", json={"title": "Revised", "body": "Confirm fuse"}).status_code == 200
    assert alice.patch(f"/api/v1/workspaces/{other}/notes/{note['id']}",
                       json={"title": "Wrong workspace", "body": ""}).status_code == 404

    for client, target, filename, data in [
        (alice, library_chat, "owned-guide.txt", b"The amber fuse protects the rail."),
        (alice, other_chat, "other-workspace.txt", b"Out-of-workspace confidential content."),
        (bob, bob_chat, "bob.txt", b"Other owner confidential content."),
    ]:
        upload = client.post("/api/v1/documents/upload", data={"chat_id": target},
                             files={"file": (filename, data, "text/plain")})
        assert upload.status_code == 201
        assert process_next(env[0])

    model = ResearchModel()
    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: model)
    result = request_research(alice, chat, include_web=True)
    assert result.status_code == 200, result.text
    events = read_events(result.text)
    assert any(kind == "progress" and data["stage"] == "web" for kind, data in events)
    assert any(kind == "progress" and data.get("warnings") for kind, data in events)
    assert events[-1][0] == "done", result.text
    answer = events[-1][1]["messages"][-1]
    assert "Invented bibliography" not in answer["content"] and "owned-guide.txt" in answer["content"]
    assert [citation["filename"] for citation in answer["citations"]] == ["owned-guide.txt"]
    assert "confidential content" not in model.prompts[0][-1].content
    assert bob.post("/api/v1/chat/stream", json={"chat_id": chat, "scope": "deep", "request_id": str(uuid4()),
                                                "expected_revision": 0, "question": "Borrow report."}).status_code == 404

    root = f"/api/v1/workspaces/{own}"
    documents = alice.get(root + "/documents").json()
    assert [item["filename"] for item in documents] == ["owned-guide.txt"]
    assert documents[0]["file_type"] == "txt" and documents[0]["processing_progress"] == 100
    assert "extracted_text" not in documents[0] and "stored_filename" not in documents[0]
    assert bob.get(root + "/documents").status_code == 404
    assert alice.post(f"/api/v1/documents/{documents[0]['id']}/reindex").status_code == 202
    reindex = alice.get(root + "/documents").json()[0]
    assert reindex["status"] == "READY" and reindex["reindex_status"] == "PENDING" and reindex["processing_progress"] == 0
    report = alice.get(root + "/reports").json()[0]
    assert report["id"] == answer["turn_id"]
    report_url = root + f"/reports/{report['id']}"
    assert bob.get(report_url, params={"format": "md"}).status_code == 404
    assert alice.get(f"/api/v1/workspaces/{other}/reports/{report['id']}", params={"format": "md"}).status_code == 404
    markdown = alice.get(report_url, params={"format": "md"})
    assert markdown.content.startswith(b"## Executive summary")
    assert "attachment" in markdown.headers["content-disposition"]
    pdf = alice.get(report_url, params={"format": "pdf"})
    assert pdf.status_code == 200, pdf.text if pdf.status_code != 200 else ""
    with pymupdf.open(stream=pdf.content, filetype="pdf") as document:
        assert "Executive summary" in document[0].get_text()

    assert bob.delete(root).status_code == 404
    assert alice.delete(root).json()["cleanup_pending"] == 0
    assert alice.get(report_url, params={"format": "md"}).status_code == 404
    assert alice.get(f"/api/v1/conversations/{library_chat}").status_code == 404
    assert alice.get(f"/api/v1/conversations/{other_chat}").status_code == 200
    assert alice.delete(root).status_code == 200


def test_deep_research_deadline_cancels_provider_and_saves_no_report(env, monkeypatch):
    alice, _ = signup()
    workspace = create_workspace(alice)
    chat = create_chat(alice, workspace)
    stopped = []

    class SlowModel:
        async def ainvoke(self, prompt):
            try:
                await asyncio.Future()
            finally:
                stopped.append(True)

    monkeypatch.setattr(settings, "RESEARCH_TIMEOUT_SECONDS", 0.06)
    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: SlowModel())
    result = request_research(alice, chat)
    assert read_events(result.text)[-1][0] == "error"
    assert stopped == [True]
    assert alice.get(f"/api/v1/workspaces/{workspace}/reports").json() == []
    assert alice.get(f"/api/v1/conversations/{chat}/messages").json()["messages"] == []


def test_supervisor_routes_modes_and_bounds_tools_and_followups(monkeypatch):
    calls = []

    class Web:
        async def search(self, query, limit):
            calls.append(("search", query))
            return [SearchResult("Public rail handbook", "https://public.example/rail")]

    async def document_chat():
        return {"status": "NO_CONTEXT", "answer": "Archive empty", "citations": []}

    async def document(query):
        calls.append(("document", query))
        return [{"chunk_id": "rail-doc", "document_id": "doc", "filename": "Rail guide",
                 "content": "The amber fuse protects the rail."}]

    async def web(url, query):
        calls.append(("read", query))
        return url, "A second source states that an amber fuse protects this rail."

    class Verifier(ResearchModel):
        async def ainvoke(self, prompt):
            if "Break the user objective" in prompt[0].content:
                return AIMessage(content='{"questions":["rail protection"]}')
            return AIMessage(content='{"gaps":["private follow-up"],"conflicts":'
                                     '[{"sources":["S1","S2"],"issue":"Check product versions"}]}')

    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: Verifier())
    monkeypatch.setattr(settings, "RESEARCH_MAX_TOOL_CALLS", 4)
    monkeypatch.setattr(settings, "RESEARCH_MAX_ITERATIONS", 4)
    tools = ResearchTools(lambda: ["General chat prompt"], document_chat, document, Web(), web)
    budget = ResearchBudget()
    graph = create_supervisor(tools, budget)

    async def run():
        assert (await graph.ainvoke({"mode": "general"}))["status"] == "READY"
        assert (await graph.ainvoke({"mode": "document"}))["answer"] == "Archive empty"
        return await graph.ainvoke({"mode": "deep", "objective": "rail safety", "include_web": True})

    result = asyncio.run(run())
    assert calls == [("document", "rail protection"), ("search", "rail protection"),
                     ("read", "rail protection"), ("document", "private follow-up")]
    assert result["iteration"] == 2 and budget.calls == 4
    assert budget.tokens < settings.RESEARCH_TOKEN_BUDGET
    assert result["citations"][1]["source_type"] == "web"
    assert result["citations"][1]["url"].endswith("/rail")
    assert "Check product versions" in result["prompt"][-1].content


@pytest.mark.parametrize("url", ["http://example.test", "file:///etc/passwd", "https://localhost/",
                                  "https://127.0.0.1/", "https://example.test:123/",
                                  "https://name:secret@example.test/", "https://example.test\\invalid"])
def test_public_page_reader_requires_safe_https_urls(url):
    with pytest.raises(ValueError):
        web_research.public_url(url)


def test_web_redirect_is_revalidated_and_connection_uses_pinned_address(monkeypatch):
    requests = []

    async def resolve(host):
        if host == "public.example":
            return "93.184.216.34"
        raise ValueError("Nonpublic address denied")

    def response(request):
        requests.append(request)
        return httpx.Response(302, headers={"location": "https://unavailable.example/private"})

    client = httpx.AsyncClient
    monkeypatch.setattr(web_research, "_resolve_public", resolve)
    monkeypatch.setattr(web_research.httpx, "AsyncClient",
                        lambda **kwargs: client(transport=httpx.MockTransport(response), **kwargs))
    with pytest.raises(ValueError, match="Nonpublic address"):
        asyncio.run(web_research.read_page("https://public.example/start", "rail"))
    assert len(requests) == 1
    assert requests[0].url.host == "93.184.216.34" and requests[0].headers["host"] == "public.example"
    assert requests[0].extensions["sni_hostname"] == "public.example"


def test_postgres_workspace_migration_is_repeatable_and_constrains_owners(pg_engine):
    schema = f"phase3_upgrade_{uuid4().hex}"
    with pg_engine.begin() as connection:
        connection.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
    isolated = create_engine(pg_engine.url, connect_args={"options": f"-csearch_path={schema},public"})
    ids = [str(uuid4()) for _ in range(4)]
    try:
        migrate_phase2(isolated)
        assert not inspect(isolated).has_table("research_workspaces", schema=schema)
        factory = sessionmaker(bind=isolated)
        with factory() as db:
            db.add_all([User(id=value, email=f"{value}@example.test", password_hash="fixture") for value in ids[:2]])
            db.flush()
            db.add(Conversation(id=ids[3], user_id=ids[1], title="Existing personal chat"))
            db.commit()
        migrate_phase3(isolated)
        migrate_phase3(isolated)
        assert inspect(isolated).has_table("workspace_notes", schema=schema)
        with factory() as db:
            assert db.get(Conversation, ids[3]).title == "Existing personal chat"
            db.add(ResearchWorkspace(id=ids[2], user_id=ids[0], title="Owned"))
            db.flush()
            db.add(WorkspaceConversation(chat_id=ids[3], workspace_id=ids[2], user_id=ids[0]))
            with pytest.raises(IntegrityError):
                db.flush()
    finally:
        isolated.dispose()
        with pg_engine.begin() as connection:
            connection.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')


def test_compatible_provider_uses_configured_model_and_preserves_stream_usage(monkeypatch):
    from app.core import llm

    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        if requests[-1]["stream"]:
            return httpx.Response(200, text=(
                'data: {"choices":[{"delta":{"content":"Supported"}}]}\n\n'
                'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
                'data: {"choices":[],"usage":{"prompt_tokens":4,"completion_tokens":2,"total_tokens":6}}\n\n'
                'data: [DONE]\n\n'
            ))
        return httpx.Response(200, json={"choices": [{"message": {"content": "Prepared"}}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    monkeypatch.setattr(settings, "LLM_PROVIDER", "compatible")
    monkeypatch.setattr(settings, "COMPATIBLE_LLM_MODEL", "fixture")
    monkeypatch.setattr(settings, "COMPATIBLE_LLM_TOKEN_LIMIT_FIELD", "max_completion_tokens")

    async def run():
        model = llm.get_llm(max_tokens=256)
        assert (await model.ainvoke("Plan the research")).content == "Prepared"
        chunks = [chunk async for chunk in model.astream("Write the report")]
        assert chunks[0].content == "Supported"
        assert chunks[1].response_metadata["finish_reason"] == "stop"
        assert chunks[-1].usage_metadata["total_tokens"] == 6
        monkeypatch.setattr(settings, "COMPATIBLE_LLM_STREAMING", False)
        with pytest.raises(RuntimeError, match="does not support streaming"):
            _ = [chunk async for chunk in model.astream("Write the report")]

    asyncio.run(run())
    assert all(body["model"] == "fixture" and body["max_completion_tokens"] == 256 for body in requests)


def test_personal_document_listing_and_stateless_rag_exclude_workspace_files(env, monkeypatch):
    from app.services.document_ingestion import process_next

    alice, _ = signup()
    workspace = create_workspace(alice)
    chat = create_chat(alice, workspace)
    for fields, name, contents in (
        ({}, "personal.txt", b"The personal guide describes a wire fuse."),
        ({"chat_id": chat}, "workspace.txt", b"The private workspace guide describes a rail regulator."),
    ):
        response = alice.post("/api/v1/documents/upload", data=fields, files={"file": (name, contents, "text/plain")})
        assert response.status_code == 201
        assert process_next(env[0])

    model_calls = []

    class Model:
        def invoke(self, messages):
            model_calls.append(messages[-1].content)
            return AIMessage(content="The personal guide describes a wire fuse [S1].")

    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: Model())
    documents = alice.get("/api/v1/documents").json()["documents"]
    response = alice.post("/api/v1/chat", json={"question": "What does the guide describe?"})
    assert response.status_code == 200
    assert [record["filename"] for record in documents] == ["personal.txt"]
    assert [citation["filename"] for citation in response.json()["citations"]] == ["personal.txt"]
    assert len(model_calls) == 1 and "private workspace guide" not in model_calls[0]


def test_model_generated_bibliography_never_reaches_the_research_stream(env, monkeypatch):
    from app.services.document_ingestion import process_next

    alice, _ = signup()
    chat = create_chat(alice, create_workspace(alice))
    upload = alice.post("/api/v1/documents/upload", data={"chat_id": chat}, files={
        "file": ("guide.txt", b"The fuse protects the rail.", "text/plain"),
    })
    assert upload.status_code == 201
    assert process_next(env[0])

    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: ResearchModel())
    result = request_research(alice, chat)
    events = read_events(result.text)
    assert events[-1][0] == "done", result.text
    assert "Invented bibliography" not in result.text
    assert "guide.txt" in events[-1][1]["messages"][-1]["content"]


def test_web_reader_rejects_virtual_cloud_platform_addresses_before_connecting(monkeypatch):
    import socket

    async def resolve(loop, host, port, **kwargs):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("168.63.129.16", port)),
        ]

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", resolve)
    with pytest.raises(ValueError, match="public addresses"):
        asyncio.run(web_research._resolve_public("public.example"))


def test_workspace_cleanup_retry_remains_discoverable_after_reloading(env, monkeypatch):
    from app.api.v1.endpoints import workspaces

    alice, _ = signup()
    bob, _ = signup("cleanup-bob@example.test")
    workspace = create_workspace(alice)
    chat = create_chat(alice, workspace)
    upload = alice.post("/api/v1/documents/upload", data={"chat_id": chat}, files={
        "file": ("queued.txt", b"Pending storage deletion.", "text/plain"),
    })
    assert upload.status_code == 201
    endpoint = f"/api/v1/workspaces/{workspace}"
    with monkeypatch.context() as failure:
        failure.setattr(workspaces, "cleanup_document_files", lambda *_: 1)
        assert alice.delete(endpoint).json()["cleanup_pending"] == 1
    assert alice.get("/api/v1/workspaces").json() == []
    assert alice.get("/api/v1/workspaces/cleanup").json() == [workspace]
    assert bob.get("/api/v1/workspaces/cleanup").json() == []
    assert alice.delete(endpoint).json()["cleanup_pending"] == 0
    assert alice.get("/api/v1/workspaces/cleanup").json() == []


def test_workspace_reports_are_pageable_with_a_stable_order(env):
    from datetime import datetime, timezone
    from app.models.conversation import ConversationTurn

    alice, session = signup()
    workspace = create_workspace(alice)
    chat = create_chat(alice, workspace)
    ids = sorted([str(uuid4()), str(uuid4())])
    created = datetime.now(timezone.utc)
    with env[0]() as db:
        for number, identifier in enumerate(ids, 1):
            db.add(ConversationTurn(id=identifier, conversation_id=chat, user_id=session["user"]["id"],
                                    turn_number=number, scope="deep", question="Rail research", answer=REPORT,
                                    status="SUCCESS", created_at=created))
        db.commit()
    endpoint = f"/api/v1/workspaces/{workspace}/reports"
    assert [row["id"] for row in alice.get(endpoint, params={"limit": 1}).json()] == [ids[0]]
    assert [row["id"] for row in alice.get(endpoint, params={"limit": 1, "before": ids[0]}).json()] == [ids[1]]
    unrelated = create_workspace(alice, "Unrelated workspace")
    assert alice.get(f"/api/v1/workspaces/{unrelated}/reports", params={"before": ids[0]}).status_code == 404


def test_provider_truncation_does_not_commit_a_report(env, monkeypatch):
    from app.services.document_ingestion import process_next

    alice, _ = signup()
    workspace = create_workspace(alice)
    chat = create_chat(alice, workspace)
    assert alice.post("/api/v1/documents/upload", data={"chat_id": chat}, files={
        "file": ("guide.txt", b"The fuse protects the rail.", "text/plain"),
    }).status_code == 201
    assert process_next(env[0])

    class TruncatedModel(ResearchModel):
        async def astream(self, prompt):
            yield AIMessageChunk(content=REPORT, response_metadata={"finish_reason": "MAX_TOKENS"})

    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: TruncatedModel())
    result = request_research(alice, chat)
    assert read_events(result.text)[-1][0] == "error"
    assert "Executive summary" not in result.text
    assert alice.get(f"/api/v1/workspaces/{workspace}/reports").json() == []
