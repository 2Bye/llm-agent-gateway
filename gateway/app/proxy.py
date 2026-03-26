"""
Streaming SSE proxy — forwards requests to LLM providers and streams responses.
Measures TTFT (time-to-first-token) and TPOT (time-per-output-token).
"""

from __future__ import annotations

import json
import time
from typing import AsyncGenerator

import httpx
from fastapi import HTTPException
from fastapi.responses import StreamingResponse, JSONResponse

from .models import ChatCompletionRequest, ProviderStatus
from .providers import provider_registry


async def proxy_request(
    request: ChatCompletionRequest,
    provider: ProviderStatus,
) -> StreamingResponse | JSONResponse:
    """Proxy the chat completion request to the selected provider."""
    url = f"{provider.config.url}/v1/chat/completions"
    payload = request.model_dump()
    start_time = time.time()

    try:
        if request.stream:
            return await _proxy_streaming(url, payload, provider, start_time)
        else:
            return await _proxy_non_streaming(url, payload, provider, start_time)
    except httpx.TimeoutException:
        provider_registry.record_error(provider.config.id)
        raise HTTPException(status_code=504, detail="Provider timeout")
    except httpx.ConnectError:
        provider_registry.record_error(provider.config.id)
        raise HTTPException(status_code=502, detail="Provider connection error")
    except Exception as e:
        provider_registry.record_error(provider.config.id)
        raise HTTPException(status_code=502, detail=f"Provider error: {str(e)}")


async def _proxy_non_streaming(
    url: str,
    payload: dict,
    provider: ProviderStatus,
    start_time: float,
) -> JSONResponse:
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(url, json=payload)

    latency_ms = (time.time() - start_time) * 1000

    if resp.status_code >= 500:
        provider_registry.record_error(provider.config.id)
        raise HTTPException(status_code=resp.status_code, detail=resp.text)

    provider_registry.record_success(provider.config.id, latency_ms)

    data = resp.json()
    # Enrich with cost info
    usage = data.get("usage", {})
    total_tokens = usage.get("total_tokens", 0)
    data["_platform_meta"] = {
        "provider_id": provider.config.id,
        "provider_name": provider.config.name,
        "latency_ms": round(latency_ms, 2),
        "cost": round(total_tokens * provider.config.price_per_token, 6),
    }

    return JSONResponse(content=data, headers={"X-Provider": provider.config.name})


async def _proxy_streaming(
    url: str,
    payload: dict,
    provider: ProviderStatus,
    start_time: float,
) -> StreamingResponse:
    """Stream SSE from provider to client, measuring TTFT and TPOT."""

    async def generate() -> AsyncGenerator[str, None]:
        first_token_time = None
        token_count = 0
        token_times: list[float] = []
        last_token_time = start_time

        async with httpx.AsyncClient(timeout=120.0) as client:
            async with client.stream("POST", url, json=payload) as resp:
                if resp.status_code >= 500:
                    provider_registry.record_error(provider.config.id)
                    yield f"data: {{\"error\": \"Provider returned {resp.status_code}\"}}\n\n"
                    return

                async for line in resp.aiter_lines():
                    if not line:
                        continue

                    now = time.time()

                    if line.startswith("data: "):
                        data_str = line[6:]
                        if data_str.strip() == "[DONE]":
                            yield f"{line}\n\n"
                            break

                        try:
                            chunk = json.loads(data_str)
                            choices = chunk.get("choices", [])
                            if choices:
                                delta = choices[0].get("delta", {})
                                content = delta.get("content", "")
                                if content:
                                    token_count += 1
                                    if first_token_time is None:
                                        first_token_time = now
                                    else:
                                        token_times.append(now - last_token_time)
                                    last_token_time = now
                        except json.JSONDecodeError:
                            pass

                    yield f"{line}\n\n"

        # Record metrics after stream completes
        total_latency_ms = (time.time() - start_time) * 1000
        provider_registry.record_success(provider.config.id, total_latency_ms)

        # Store metrics for the metrics module to pick up
        ttft = (first_token_time - start_time) if first_token_time else 0
        avg_tpot = (sum(token_times) / len(token_times)) if token_times else 0

        # Emit a final metadata event (non-standard, for platform use)
        meta = {
            "provider_id": provider.config.id,
            "provider_name": provider.config.name,
            "ttft_ms": round(ttft * 1000, 2),
            "avg_tpot_ms": round(avg_tpot * 1000, 2),
            "total_tokens": token_count,
            "total_latency_ms": round(total_latency_ms, 2),
            "cost": round(token_count * provider.config.price_per_token, 6),
        }
        yield f"data: {json.dumps({'_platform_meta': meta})}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Provider": provider.config.name,
        },
    )
