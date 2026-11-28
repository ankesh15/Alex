import asyncio
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, AIMessageChunk

from app.api.main import app
from app.config import settings
from app.core.auth import COOKIE_NAME
from app.models.conversation import ConversationTurn
from app.services.grounding import CLARIFICATION_MESSAGE
from test_auth import env, signup, upload

pytestmark = pytest.mark.real_auth
PATH = "/api/v1/chat/stream"


def conversation(client):
    return client.post("/api/v1/conversations", json={}).json()["id"]


def payload(chat_id, revision=0, **fields):
    return {"chat_id": chat_id, "request_id": str(uuid4()), "expected_revision": revision,
            "question": "Explain it", "scope": "general", **fields}


def events(text):
    frames = []
    for block in text.strip().split("\n\n"):
        if block.startswith("event:"):
            name, data = block.splitlines()
            frames.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return frames


class Model:
    def __init__(self, parts=("Hello", " there 🌱"), fails=False):
        self.parts = parts
        self.fails = fails
        self.prompts = []
        self.rewrites = []

    async def ainvoke(self, prompt):
        self.rewrites.append(prompt)
        return AIMessage(content='{"status":"rewritten","query":"Rewritten research query"}', usage_metadata={"input_tokens": 2, "output_tokens": 2,
                                                                             "total_tokens": 4})

    async def astream(self, prompt):
        self.prompts.append(prompt)
        for text in self.parts:
            yield AIMessageChunk(content=text)
        if self.fails:
            raise ConnectionError("upstream error with private payload")
        yield AIMessageChunk(content="", usage_metadata={"input_tokens": 4, "output_tokens": 3, "total_tokens": 7})


def test_stream_requires_auth_csrf_and_owned_conversation(env):
    alice, _ = signup()
    bob, _ = signup("bob@example.test")
    body = payload(conversation(alice))
    assert TestClient(app).post(PATH, json=body).status_code == 401
    assert alice.post(PATH, json=body, headers={"X-CSRF-Token": "invalid"}).status_code == 403
    assert bob.post(PATH, json=body).status_code == 404


def test_stream_deltas_commit_once_and_replay_after_lost_receipt(env, monkeypatch):
    client, _ = signup()
    chat_id = conversation(client)
    body = payload(chat_id)
    model = Model()
    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: model)

    response = client.post(PATH, json=body)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"
    frames = events(response.text)
    assert frames[1:3] == [("delta", {"text": "Hello"}), ("delta", {"text": " there 🌱"})]
    assert frames[-1][0] == "done"
    assert frames[-1][1]["messages"][1]["tokenUsage"]["total_tokens"] == 7
    replay = client.post(PATH, json=body)
    assert events(replay.text) == [frames[0], frames[-1]]
    assert len(model.prompts) == 1
    assert client.post(PATH, json={**body, "question": "Different text"}).status_code == 409
    history = client.get(f"/api/v1/conversations/{chat_id}/messages").json()
    assert [(row["role"], row["content"]) for row in history["messages"]] == [
        ("user", "Explain it"), ("assistant", "Hello there 🌱"),
    ]


def test_stream_error_leaves_history_empty_and_same_request_can_retry(env, monkeypatch):
    client, _ = signup()
    chat_id = conversation(client)
    body = payload(chat_id)
    model = Model(parts=("Partial answer",), fails=True)
    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: model)
    response = client.post(PATH, json=body)
    assert events(response.text)[-1][0] == "error"
    assert "private payload" not in response.text
    assert client.get(f"/api/v1/conversations/{chat_id}/messages").json()["messages"] == []
    model.fails = False
    assert events(client.post(PATH, json=body).text)[-1][0] == "done"


def test_stream_timeout_cancels_upstream_and_emits_terminal_error(env, monkeypatch):
    client, _ = signup()
    chat_id = conversation(client)
    closed = []

    class SlowModel:
        async def astream(self, _):
            try:
                yield AIMessageChunk(content="Partial")
                await asyncio.Future()
            finally:
                closed.append(True)

    monkeypatch.setattr(settings, "CHAT_STREAM_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: SlowModel())
    response = client.post(PATH, json=payload(chat_id))
    assert events(response.text)[-1][0] == "error"
    assert "timed out" in response.text and closed == [True]
    assert client.get(f"/api/v1/conversations/{chat_id}/messages").json()["messages"] == []


def test_regeneration_replaces_only_latest_answer_and_excludes_it_from_prompt(env, monkeypatch):
    client, _ = signup()
    chat_id = conversation(client)
    model = Model(parts=("Original answer",))
    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: model)
    original = payload(chat_id)
    first = events(client.post(PATH, json=original).text)[-1][1]
    turn_id = first["messages"][1]["turn_id"]
    model.parts = ("Replacement answer",)
    regenerate = {"chat_id": chat_id, "request_id": str(uuid4()), "expected_revision": 1,
                  "regenerate_turn_id": turn_id}
    receipt = events(client.post(PATH, json=regenerate).text)[-1][1]
    assert receipt["revision"] == 2
    assert receipt["messages"][1]["turn_id"] == turn_id
    assert receipt["messages"][1]["content"] == "Replacement answer"
    assert all(message.content != "Original answer" for message in model.prompts[-1])
    assert client.post(PATH, json=original).status_code == 409
    assert events(client.post(PATH, json=regenerate).text)[-1][1] == receipt
    with env[0]() as db:
        assert db.query(ConversationTurn).count() == 1


def test_document_stream_reuses_rag_retrieval_and_returns_citations(env, monkeypatch):
    client, _ = signup()
    chat_id = conversation(client)
    document_id = upload(client, chat_id)
    model = Model(parts=("Grounded answer [S", "99] with [S", "1]."))
    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: model)
    result = client.post(PATH, json=payload(chat_id, question="What does the private document say?",
                                            scope="document", document_id=document_id))
    frames = events(result.text)
    assert frames[-1][0] == "done", result.text
    assert "[S99]" not in result.text
    assert frames[-1][1]["messages"][1]["citations"][0]["document_id"] == document_id
    followup = client.post(PATH, json=payload(chat_id, 1, scope="document", document_id=document_id))
    assert events(followup.text)[-1][1]["messages"][1]["tokenUsage"]["total_tokens"] == 11
    assert len(model.rewrites) == 1


def test_empty_research_stream_is_retryable_and_does_not_commit(env, monkeypatch):
    client, _ = signup()
    chat_id = conversation(client)
    document_id = upload(client, chat_id)
    body = payload(chat_id, question="What does the private document say?", scope="document", document_id=document_id)
    model = Model(parts=(" ",))
    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: model)
    result = events(client.post(PATH, json=body).text)
    assert result[-1][0] == "error" and result[-1][1]["retryable"]
    assert client.get(f"/api/v1/conversations/{chat_id}/messages").json()["messages"] == []
    model.parts = ("Grounded answer [S1].",)
    assert events(client.post(PATH, json=body).text)[-1][0] == "done"


def test_ambiguous_research_preserves_the_question_for_clarification(env, monkeypatch):
    client, _ = signup()
    chat_id = conversation(client)
    upload(client, chat_id)
    model = Model(parts=("Grounded answer [S1].",))
    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: model)
    first = client.post(PATH, json=payload(chat_id, scope="all"))
    assert events(first.text)[-1][1]["messages"][1]["content"] == CLARIFICATION_MESSAGE
    assert not model.prompts and not model.rewrites
    followup = client.post(PATH, json=payload(chat_id, 1, question="The private document", scope="all"))
    assert events(followup.text)[-1][0] == "done"
    dialogue = json.loads(model.rewrites[0][-1].content)["dialogue"]
    assert [message["text"] for message in dialogue] == ["Explain it", CLARIFICATION_MESSAGE]


def test_disconnect_closes_gemini_stream_before_saving(env, monkeypatch):
    client, session = signup()
    chat_id = conversation(client)
    body = json.dumps(payload(chat_id)).encode()
    wire = []

    class SlowModel:
        async def astream(self, _):
            try:
                yield AIMessageChunk(content="First chunk")
                await asyncio.Future()
            finally:
                wire.append("provider closed")

    monkeypatch.setattr("app.core.llm.get_llm", lambda **_: SlowModel())

    async def simulate_disconnect():
        disconnected = asyncio.Event()
        received = False

        async def receive():
            nonlocal received
            if not received:
                received = True
                return {"type": "http.request", "body": body, "more_body": False}
            await disconnected.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start":
                assert message["status"] == 200
            elif b"First chunk" in message.get("body", b""):
                wire.append("delta received")
                disconnected.set()

        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
                 "method": "POST", "scheme": "http", "path": PATH, "raw_path": PATH.encode(), "root_path": "",
                 "query_string": b"", "client": ("127.0.0.1", 12345), "server": ("testserver", 80),
                 "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                             (b"x-csrf-token", session["csrf_token"].encode()),
                             (b"cookie", f"{COOKIE_NAME}={client.cookies.get(COOKIE_NAME)}".encode())]}
        await asyncio.wait_for(app(scope, receive, send), timeout=5)

    asyncio.run(simulate_disconnect())
    assert wire == ["delta received", "provider closed"]
    assert client.get(f"/api/v1/conversations/{chat_id}/messages").json()["messages"] == []
