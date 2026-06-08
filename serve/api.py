"""FastAPI server for HAI-1.0 with OpenAI-compatible endpoints."""

from __future__ import annotations

import json
import time
import uuid
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import BaseModel, Field

from engine.orchestrator import HAIOrchestrator, HAIResult

app = FastAPI(
    title="HAI-1.0",
    description="Mixture-of-Specialists AI coding system",
    version="1.0.0",
)

# Global orchestrator — initialized on first request
_orchestrator: HAIOrchestrator | None = None
_repo_path: str = "."


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    model: str = "hai-1.0"
    messages: list[ChatMessage]
    stream: bool = False
    repo_path: str = "."
    temperature: float = 0.2
    max_tokens: int = 2048


class ChatCompletionChoice(BaseModel):
    index: int = 0
    message: ChatMessage
    finish_reason: str = "stop"


class ChatCompletionResponse(BaseModel):
    id: str
    object: str = "chat.completion"
    created: int
    model: str
    choices: list[ChatCompletionChoice]
    hai_verified: bool = False
    hai_attempts: int = 0
    hai_task_type: str = ""


class FixRequest(BaseModel):
    repo_path: str
    request: str
    file_path: str | None = None


def _get_orchestrator(repo_path: str) -> HAIOrchestrator:
    global _orchestrator, _repo_path
    if _orchestrator is None or _repo_path != repo_path:
        _orchestrator = HAIOrchestrator(repo_path, use_vllm=False)
        _repo_path = repo_path
    return _orchestrator


def _extract_user_message(messages: list[ChatMessage]) -> str:
    for msg in reversed(messages):
        if msg.role == "user":
            return msg.content
    return messages[-1].content if messages else ""


def _result_to_response(result: HAIResult, model: str) -> ChatCompletionResponse:
    return ChatCompletionResponse(
        id=f"chatcmpl-{uuid.uuid4().hex[:12]}",
        created=int(time.time()),
        model=model,
        choices=[
            ChatCompletionChoice(
                message=ChatMessage(role="assistant", content=result.code),
            )
        ],
        hai_verified=result.verified,
        hai_attempts=result.attempts,
        hai_task_type=result.task_type.value,
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "version": "1.0.0"}


@app.post("/v1/chat/completions")
async def chat_completions(request: ChatCompletionRequest) -> ChatCompletionResponse | StreamingResponse:
    """OpenAI-compatible chat completions endpoint."""
    user_msg = _extract_user_message(request.messages)
    orchestrator = _get_orchestrator(request.repo_path)

    if request.stream:
        return StreamingResponse(
            _stream_response(orchestrator, user_msg, request.model),
            media_type="text/event-stream",
        )

    result = await orchestrator.run(user_msg)
    return _result_to_response(result, request.model)


async def _stream_response(
    orchestrator: HAIOrchestrator,
    user_msg: str,
    model: str,
) -> AsyncIterator[str]:
    """SSE stream for chat completions."""
    result = await orchestrator.run(user_msg)
    chunk = {
        "id": f"chatcmpl-{uuid.uuid4().hex[:12]}",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "delta": {"content": result.code}, "finish_reason": None}],
    }
    yield f"data: {json.dumps(chunk)}\n\n"
    done = {
        **chunk,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        "hai_verified": result.verified,
    }
    yield f"data: {json.dumps(done)}\n\n"
    yield "data: [DONE]\n\n"


@app.post("/complete")
async def complete(request: FixRequest) -> ChatCompletionResponse:
    """HAI-native completion endpoint."""
    orchestrator = _get_orchestrator(request.repo_path)
    result = await orchestrator.run(request.request)
    return _result_to_response(result, "hai-1.0")


@app.post("/fix")
async def fix(request: FixRequest) -> ChatCompletionResponse:
    """Fix endpoint — routes to HAI-Fixer."""
    orchestrator = _get_orchestrator(request.repo_path)
    result = await orchestrator.run(f"fix: {request.request}")
    return _result_to_response(result, "hai-fixer")


@app.post("/review")
async def review(request: FixRequest) -> ChatCompletionResponse:
    """Review endpoint — routes to HAI-Reviewer."""
    orchestrator = _get_orchestrator(request.repo_path)
    result = await orchestrator.run(f"review: {request.request}")
    return _result_to_response(result, "hai-reviewer")


def main() -> None:
    import uvicorn

    uvicorn.run("serve.api:app", host="0.0.0.0", port=8000, reload=False)


if __name__ == "__main__":
    main()
