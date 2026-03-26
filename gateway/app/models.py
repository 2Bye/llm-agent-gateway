"""Pydantic models / schemas for the agent platform."""

from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


# ── Chat Completion (OpenAI-compatible) ────────────────────────────────────

class ChatMessage(BaseModel):
    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    model: str
    messages: list[ChatMessage]
    stream: bool = False
    max_tokens: int | None = Field(default=256)
    temperature: float = 0.7


class ChatChoice(BaseModel):
    index: int = 0
    message: ChatMessage
    finish_reason: str = "stop"


class UsageInfo(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatCompletionResponse(BaseModel):
    id: str = Field(default_factory=lambda: f"chatcmpl-{uuid.uuid4().hex[:12]}")
    object: str = "chat.completion"
    created: int = Field(default_factory=lambda: int(time.time()))
    model: str = ""
    choices: list[ChatChoice] = []
    usage: UsageInfo = Field(default_factory=UsageInfo)


# ── LLM Provider ──────────────────────────────────────────────────────────

class BalancingStrategy(str, Enum):
    ROUND_ROBIN = "round_robin"
    WEIGHTED = "weighted"
    LATENCY_BASED = "latency_based"
    HEALTH_AWARE = "health_aware"


class ProviderConfig(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    name: str
    url: str
    models: list[str]
    price_per_token: float = 0.0
    rate_limit: int = 100  # requests per minute
    priority: int = 1
    weight: float = 1.0
    is_active: bool = True


class ProviderHealth(BaseModel):
    provider_id: str
    is_healthy: bool = True
    avg_latency_ms: float = 0.0
    total_requests: int = 0
    error_count: int = 0
    last_error_time: float | None = None
    consecutive_errors: int = 0


class ProviderStatus(BaseModel):
    config: ProviderConfig
    health: ProviderHealth


# ── A2A Agent Registry ────────────────────────────────────────────────────

class AgentCard(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    name: str
    description: str = ""
    url: str
    methods: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    registered_at: float = Field(default_factory=time.time)


# ── Auth ──────────────────────────────────────────────────────────────────

class TokenRequest(BaseModel):
    api_key: str
    role: str = "user"  # "user" or "admin"


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 3600


# ── Guardrails ────────────────────────────────────────────────────────────

class GuardrailViolation(BaseModel):
    type: str
    message: str
    severity: str = "high"  # low, medium, high


class GuardrailResult(BaseModel):
    passed: bool
    violations: list[GuardrailViolation] = Field(default_factory=list)
