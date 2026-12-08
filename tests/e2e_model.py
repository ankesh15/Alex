"""Deterministic, local Chat Completions fixture for browser tests."""
import asyncio
import json

from fastapi import FastAPI
from fastapi.responses import StreamingResponse

app = FastAPI()
USAGE = {"prompt_tokens": 20, "completion_tokens": 20, "total_tokens": 40}
REPORT = """## Executive summary

An amber fuse protects the research rail [S1].

## Key findings

The amber fuse is the protective component [S1].

## Evidence and limitations

The uploaded notes identify the fuse [S1].

## Conclusions

Use the supplied maintenance notes [S1].
"""


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/v1/chat/completions")
async def completions(payload: dict):
    prompt = " ".join(message["content"] for message in payload["messages"])
    if "Break the user objective" in prompt:
        answer = '{"questions":["An amber fuse protects the research rail."]}'
    elif "Check which parts of the objective" in prompt:
        answer = '{"gaps":[],"conflicts":[]}'
    else:
        answer = "" if payload["stream"] else "The question is clear."
    if not payload["stream"]:
        return {"choices": [{"message": {"content": answer}}], "usage": USAGE}

    async def stream():
        if "Write a Markdown research report" in prompt:
            parts = [REPORT]
        else:
            parts = ["First streamed text.", " This should not be saved after cancellation."]
        for index, part in enumerate(parts):
            if index:
                await asyncio.sleep(10)
            yield "data: " + json.dumps({"choices": [{"delta": {"content": part}}]}) + "\n\n"
        yield 'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
        yield "data: " + json.dumps({"choices": [], "usage": USAGE}) + "\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")
