"""
Mock LLM Provider — OpenAI-compatible API.

Configurable via environment variables:
  MODEL_NAME        — model identifier (default: gpt-4o)
  LATENCY_MIN_MS    — minimum response latency in ms (default: 100)
  LATENCY_MAX_MS    — maximum response latency in ms (default: 500)
  ERROR_RATE        — probability of returning 500 error (0.0-1.0, default: 0.0)
  TOKENS_PER_SECOND — token generation speed for streaming (default: 30)
  PORT              — listen port (default: 8001)
"""

import asyncio
import json
import os
import random
import time
import uuid
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

# ── Configuration ──────────────────────────────────────────────────────────

MODEL_NAME = os.getenv("MODEL_NAME", "gpt-4o")
LATENCY_MIN_MS = int(os.getenv("LATENCY_MIN_MS", "100"))
LATENCY_MAX_MS = int(os.getenv("LATENCY_MAX_MS", "500"))
ERROR_RATE = float(os.getenv("ERROR_RATE", "0.0"))
TOKENS_PER_SECOND = int(os.getenv("TOKENS_PER_SECOND", "30"))
PROVIDER_NAME = os.getenv("PROVIDER_NAME", "mock-provider")

app = FastAPI(title=f"Mock LLM Provider ({MODEL_NAME})")

# ── Pydantic Models ───────────────────────────────────────────────────────

class Message(BaseModel):
    role: str
    content: str

class ChatCompletionRequest(BaseModel):
    model: str
    messages: list[Message]
    stream: bool = False
    max_tokens: int | None = Field(default=256)
    temperature: float = 0.7

# ── Response generation ────────────────────────────────────────────────────

SAMPLE_RESPONSES = [
    "This is a simulated response from the mock LLM provider.",
    "I'm a mock model designed to test the agent platform infrastructure.",
    "The answer to your question involves several important considerations.",
    "Based on my analysis, here are the key points to consider.",
    "Let me provide a detailed explanation of this topic.",
]


def _random_latency() -> float:
    """Return a random latency in seconds."""
    return random.randint(LATENCY_MIN_MS, LATENCY_MAX_MS) / 1000.0


def _should_error() -> bool:
    return random.random() < ERROR_RATE


def _generate_response_text(messages: list[Message]) -> str:
    user_msg = messages[-1].content if messages else ""
    base = random.choice(SAMPLE_RESPONSES)
    return f"{base} (echo: {user_msg[:80]})"


def _make_completion_response(text: str, model: str, prompt_tokens: int) -> dict:
    completion_tokens = len(text.split())
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:12]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }


async def _stream_tokens(text: str, model: str) -> AsyncGenerator[str, None]:
    """Yield SSE chunks in OpenAI streaming format."""
    chunk_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    created = int(time.time())

    # First chunk with role
    first_chunk = {
        "id": chunk_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [
            {
                "index": 0,
                "delta": {"role": "assistant", "content": ""},
                "finish_reason": None,
            }
        ],
    }
    yield f"data: {json.dumps(first_chunk)}\n\n"

    # Token chunks
    words = text.split()
    delay = 1.0 / TOKENS_PER_SECOND
    for i, word in enumerate(words):
        token = word if i == 0 else f" {word}"
        chunk = {
            "id": chunk_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "delta": {"content": token},
                    "finish_reason": None,
                }
            ],
        }
        yield f"data: {json.dumps(chunk)}\n\n"
        await asyncio.sleep(delay)

    # Final chunk
    done_chunk = {
        "id": chunk_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model,
        "choices": [
            {"index": 0, "delta": {}, "finish_reason": "stop"}
        ],
    }
    yield f"data: {json.dumps(done_chunk)}\n\n"
    yield "data: [DONE]\n\n"


# ── Endpoints ──────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "model": MODEL_NAME,
        "provider": PROVIDER_NAME,
    }


@app.get("/v1/models")
async def list_models():
    return {
        "object": "list",
        "data": [
            {
                "id": MODEL_NAME,
                "object": "model",
                "created": int(time.time()),
                "owned_by": PROVIDER_NAME,
            }
        ],
    }


@app.post("/v1/chat/completions")
async def chat_completions(request: ChatCompletionRequest):
    # Simulate errors
    if _should_error():
        raise HTTPException(status_code=500, detail="Simulated provider error")

    # Simulate latency
    latency = _random_latency()
    await asyncio.sleep(latency)

    # Check model match
    if request.model != MODEL_NAME:
        raise HTTPException(
            status_code=404,
            detail=f"Model '{request.model}' not found. Available: {MODEL_NAME}",
        )

    prompt_tokens = sum(len(m.content.split()) for m in request.messages)
    response_text = _generate_response_text(request.messages)

    if request.stream:
        return StreamingResponse(
            _stream_tokens(response_text, request.model),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Provider": PROVIDER_NAME,
            },
        )

    return JSONResponse(
        content=_make_completion_response(response_text, request.model, prompt_tokens),
        headers={"X-Provider": PROVIDER_NAME},
    )


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8001"))
    uvicorn.run(app, host="0.0.0.0", port=port)
