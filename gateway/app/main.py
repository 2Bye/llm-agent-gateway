"""
Agent Platform Gateway — main FastAPI application.

Ties together: LLM balancer, provider registry, agent registry,
auth, guardrails, metrics, and streaming proxy.
"""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Depends, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from .config import settings
from .models import (
    ChatCompletionRequest,
    ProviderConfig,
    AgentCard,
    TokenRequest,
    BalancingStrategy,
)
from .providers import provider_registry
from .balancer import load_balancer
from .proxy import proxy_request
from .agents import agent_registry
from .auth import create_token, get_current_user, require_role
from .guardrails import check_guardrails
from .metrics import platform_metrics


# ── Lifespan — register default providers ──────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Register default mock providers on startup."""
    default_providers = [
        ProviderConfig(
            id="provider-1",
            name="mock-openai",
            url="http://localhost:8001",
            models=["gpt-4o"],
            price_per_token=0.00003,
            rate_limit=100,
            priority=1,
            weight=1.0,
        ),
        ProviderConfig(
            id="provider-2",
            name="mock-anthropic",
            url="http://localhost:8002",
            models=["claude-3-sonnet"],
            price_per_token=0.00002,
            rate_limit=80,
            priority=1,
            weight=1.0,
        ),
        ProviderConfig(
            id="provider-3",
            name="mock-openai-replica",
            url="http://localhost:8004",
            models=["gpt-4o"],
            price_per_token=0.00003,
            rate_limit=100,
            priority=2,
            weight=0.8,
        ),
    ]
    for p in default_providers:
        provider_registry.register(p)

    load_balancer.set_strategy(settings.default_strategy)
    yield


app = FastAPI(
    title="Agent Platform Gateway",
    description="A2A Agent & LLM routing platform with auth, guardrails, and observability",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Health ─────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "agent-platform-gateway",
        "timestamp": time.time(),
        "providers": len(provider_registry.list_all()),
        "agents": len(agent_registry.list_all()),
    }


# ── Auth ───────────────────────────────────────────────────────────────────

@app.post("/auth/token", response_model=None)
async def issue_token(request: TokenRequest):
    return create_token(request)


# ── Chat Completions (LLM Proxy) ──────────────────────────────────────────

@app.post("/v1/chat/completions")
async def chat_completions(
    request: ChatCompletionRequest,
    strategy: Optional[str] = Query(None, description="Balancing strategy override"),
    user: dict = Depends(get_current_user),
):
    start_time = time.time()

    # 1. Guardrails
    guard_result = check_guardrails(request)
    if not guard_result.passed:
        platform_metrics.record_request(
            provider_name="blocked",
            model=request.model,
            status_code=400,
            latency_ms=(time.time() - start_time) * 1000,
        )
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Request blocked by guardrails",
                "violations": [v.model_dump() for v in guard_result.violations],
            },
        )

    # 2. Find providers for the model
    providers = provider_registry.get_providers_for_model(request.model)
    if not providers:
        raise HTTPException(
            status_code=404,
            detail=f"No healthy provider available for model '{request.model}'",
        )

    # 3. Select provider via balancer
    selected = load_balancer.select_provider(providers, strategy)
    if selected is None:
        raise HTTPException(status_code=503, detail="All providers are unavailable")

    # 4. Proxy request
    response = await proxy_request(request, selected)

    # 5. Record metrics (non-streaming; streaming records inside proxy)
    if not request.stream:
        latency_ms = (time.time() - start_time) * 1000
        input_tokens = sum(len(m.content.split()) for m in request.messages)
        platform_metrics.record_request(
            provider_name=selected.config.name,
            model=request.model,
            status_code=200,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            cost=input_tokens * selected.config.price_per_token,
        )

    return response


# ── Provider Management ────────────────────────────────────────────────────

@app.get("/providers")
async def list_providers(user: dict = Depends(get_current_user)):
    return [p.model_dump() for p in provider_registry.list_all()]


@app.get("/providers/{provider_id}")
async def get_provider(provider_id: str, user: dict = Depends(get_current_user)):
    p = provider_registry.get(provider_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Provider not found")
    return p.model_dump()


@app.post("/providers")
async def register_provider(
    config: ProviderConfig,
    user: dict = Depends(require_role("admin")),
):
    return provider_registry.register(config).model_dump()


@app.delete("/providers/{provider_id}")
async def unregister_provider(
    provider_id: str,
    user: dict = Depends(require_role("admin")),
):
    if not provider_registry.unregister(provider_id):
        raise HTTPException(status_code=404, detail="Provider not found")
    return {"status": "removed", "provider_id": provider_id}


# ── Agent Registry ─────────────────────────────────────────────────────────

@app.get("/agents")
async def list_agents(
    method: Optional[str] = Query(None),
    name: Optional[str] = Query(None),
    user: dict = Depends(get_current_user),
):
    if method or name:
        return [a.model_dump() for a in agent_registry.search(method=method, name=name)]
    return [a.model_dump() for a in agent_registry.list_all()]


@app.get("/agents/{agent_id}")
async def get_agent(agent_id: str, user: dict = Depends(get_current_user)):
    agent = agent_registry.get(agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent.model_dump()


@app.post("/agents")
async def register_agent(
    card: AgentCard,
    user: dict = Depends(require_role("admin")),
):
    return agent_registry.register(card).model_dump()


@app.delete("/agents/{agent_id}")
async def unregister_agent(
    agent_id: str,
    user: dict = Depends(require_role("admin")),
):
    if not agent_registry.unregister(agent_id):
        raise HTTPException(status_code=404, detail="Agent not found")
    return {"status": "removed", "agent_id": agent_id}


# ── Balancer Configuration ─────────────────────────────────────────────────

@app.get("/balancer/strategy")
async def get_strategy(user: dict = Depends(get_current_user)):
    return {
        "current_strategy": load_balancer.strategy_name,
        "available": [s.value for s in BalancingStrategy],
    }


@app.put("/balancer/strategy")
async def set_strategy(
    strategy: str = Query(..., description="Strategy name"),
    user: dict = Depends(require_role("admin")),
):
    try:
        BalancingStrategy(strategy)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid strategy. Available: {[s.value for s in BalancingStrategy]}",
        )
    load_balancer.set_strategy(strategy)
    return {"status": "updated", "strategy": strategy}


# ── Metrics & Observability ────────────────────────────────────────────────

@app.get("/metrics")
async def prometheus_metrics():
    return PlainTextResponse(
        content=platform_metrics.get_prometheus_text(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


@app.get("/metrics/summary")
async def metrics_summary(user: dict = Depends(get_current_user)):
    return platform_metrics.get_summary()


# ── Run directly ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=settings.host, port=settings.port)
