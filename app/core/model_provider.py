"""Adapters for the chat capabilities used by ALEX."""
from collections.abc import AsyncIterator
from dataclasses import dataclass
import json
from typing import Protocol

import httpx
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage

from app.config import settings


class ChatModel(Protocol):
    def invoke(self, prompt: str | list[BaseMessage]) -> AIMessage: ...
    async def ainvoke(self, prompt: str | list[BaseMessage]) -> AIMessage: ...
    def astream(self, prompt: str | list[BaseMessage]) -> AsyncIterator[AIMessageChunk]: ...


@dataclass(frozen=True)
class ModelCapabilities:
    streaming: bool = True
    output_limit: bool = True


def model_capabilities() -> ModelCapabilities:
    if settings.LLM_PROVIDER == "compatible":
        return ModelCapabilities(streaming=settings.COMPATIBLE_LLM_STREAMING)
    return ModelCapabilities()


def _usage(data):
    counts = data.get("usage")
    if not counts:
        return None
    prompt = int(counts.get("prompt_tokens", 0))
    output = int(counts.get("completion_tokens", 0))
    total = int(counts.get("total_tokens", prompt + output))
    return {"input_tokens": prompt, "output_tokens": output, "total_tokens": total}


class CompatibleChatModel:
    """Chat Completions-compatible HTTP endpoint, including compatible local servers."""

    def __init__(self, temperature, max_tokens):
        self.url = settings.COMPATIBLE_LLM_URL.rstrip("/") + "/chat/completions"
        self.model = settings.COMPATIBLE_LLM_MODEL
        self.headers = {"Authorization": f"Bearer {settings.COMPATIBLE_LLM_KEY}"} if settings.COMPATIBLE_LLM_KEY else {}
        self.temperature = temperature
        self.max_tokens = max_tokens

    def _payload(self, prompt, stream=False):
        roles = {"human": "user", "ai": "assistant", "system": "system"}
        messages = ([{"role": "user", "content": prompt}] if isinstance(prompt, str)
                    else [{"role": roles[message.type], "content": message.content} for message in prompt])
        result = {"model": self.model, "messages": messages, "temperature": self.temperature, "stream": stream}
        if self.max_tokens is not None:
            result[settings.COMPATIBLE_LLM_TOKEN_LIMIT_FIELD] = self.max_tokens
        if stream and settings.COMPATIBLE_LLM_STREAM_USAGE:
            result["stream_options"] = {"include_usage": True}
        return result

    @staticmethod
    def _message(response):
        response.raise_for_status()
        data = response.json()
        return AIMessage(content=data["choices"][0]["message"].get("content") or "", usage_metadata=_usage(data))

    def invoke(self, prompt):
        with httpx.Client(timeout=60, trust_env=False) as client:
            return self._message(client.post(self.url, json=self._payload(prompt), headers=self.headers))

    async def ainvoke(self, prompt):
        async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
            return self._message(await client.post(self.url, json=self._payload(prompt), headers=self.headers))

    async def astream(self, prompt):
        if not model_capabilities().streaming:
            raise RuntimeError("The configured model does not support streaming.")
        async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
            async with client.stream("POST", self.url, json=self._payload(prompt, True), headers=self.headers) as res:
                res.raise_for_status()
                async for line in res.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    body = line[5:].strip()
                    if body == "[DONE]":
                        return
                    data = json.loads(body)
                    if "error" in data:
                        raise RuntimeError("The model stream reported an error.")
                    choices = data.get("choices", [])
                    choice = choices[0] if choices else {}
                    reason = choice.get("finish_reason")
                    yield AIMessageChunk(content=choice.get("delta", {}).get("content") or "",
                                         usage_metadata=_usage(data),
                                         response_metadata={"finish_reason": reason} if reason else {})
        raise RuntimeError("The model stream ended before sending its completion marker.")
