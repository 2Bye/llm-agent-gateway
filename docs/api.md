# API Reference

Base URL: `http://localhost:8000`

## Authentication

All protected endpoints require the `Authorization: Bearer <token>` header.

### `POST /auth/token`
Obtain a JWT token.

**Request:**
```json
{
  "api_key": "admin-key-12345",
  "role": "admin"
}
```

**Response:**
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_in": 3600
}
```

API Keys:
- `admin-key-12345` → role `admin` (full access)
- `user-key-67890` → role `user` (queries only)

---

## Chat Completions

### `POST /v1/chat/completions` 🔒
Proxied request to an LLM provider. OpenAI-compatible format.

**Query params:**
- `strategy` (optional) — override balancing strategy (`round_robin`, `weighted`, `latency_based`, `health_aware`)

**Request:**
```json
{
  "model": "gpt-4o",
  "messages": [
    {"role": "user", "content": "Hello, world!"}
  ],
  "stream": false,
  "max_tokens": 256,
  "temperature": 0.7
}
```

**Response (non-streaming):**
```json
{
  "id": "chatcmpl-abc123",
  "object": "chat.completion",
  "model": "gpt-4o",
  "choices": [{
    "index": 0,
    "message": {"role": "assistant", "content": "..."},
    "finish_reason": "stop"
  }],
  "usage": {"prompt_tokens": 5, "completion_tokens": 20, "total_tokens": 25},
  "_platform_meta": {
    "provider_id": "provider-1",
    "provider_name": "mock-openai",
    "latency_ms": 141.64,
    "cost": 0.00075
  }
}
```

**Response (streaming, `stream: true`):**
SSE stream `text/event-stream` in OpenAI format. The final chunk contains `_platform_meta` with TTFT, TPOT, and cost.

**Errors:**
- `400` — blocked by guardrails
- `401` — unauthorized
- `404` — model not found
- `503` — no available providers

---

## Provider Management

### `GET /providers` 🔒
List registered providers with their health status.

### `GET /providers/{provider_id}` 🔒
Details for a specific provider.

### `POST /providers` 🔒 (admin)
Register a new provider.

```json
{
  "name": "my-provider",
  "url": "http://provider:8000",
  "models": ["gpt-4o", "gpt-4o-mini"],
  "price_per_token": 0.00003,
  "rate_limit": 100,
  "priority": 1,
  "weight": 1.0
}
```

### `DELETE /providers/{provider_id}` 🔒 (admin)
Remove a provider.

---

## Agent Registry (A2A)

### `GET /agents` 🔒
List agents. Filters: `?method=chat`, `?name=alpha`.

### `GET /agents/{agent_id}` 🔒

### `POST /agents` 🔒 (admin)
```json
{
  "name": "CodeBot",
  "description": "Writes and reviews code",
  "url": "http://codebot:9000",
  "methods": ["code", "review"],
  "metadata": {"version": "1.0"}
}
```

### `DELETE /agents/{agent_id}` 🔒 (admin)

---

## Balancer

### `GET /balancer/strategy` 🔒
Current strategy and list of available strategies.

### `PUT /balancer/strategy?strategy=round_robin` 🔒 (admin)
Change the active strategy.

---

## Metrics and Observability

### `GET /health`
Health check (no authentication required).
```json
{"status": "healthy", "service": "agent-platform-gateway", "providers": 3, "agents": 0}
```

### `GET /metrics`
Prometheus-compatible endpoint. Exported metrics:
- `llm_request_total{provider, model, status}` — request counter
- `llm_request_duration_ms{quantile}` — latency p50/p95/p99
- `llm_ttft_seconds{quantile}` — time-to-first-token
- `llm_tpot_seconds{quantile}` — time-per-output-token
- `llm_tokens_total{direction}` — input/output tokens
- `llm_request_cost_total` — total cost
- `system_cpu_percent` — CPU usage
- `system_memory_percent` — memory usage

### `GET /metrics/summary` 🔒
JSON metrics summary.
