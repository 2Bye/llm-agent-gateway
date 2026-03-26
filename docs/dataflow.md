# Data Flow

This document describes the flow of data through the Agent Platform for all major operations.

---

## 1. Chat Completion — Non-Streaming

The primary flow for synchronous LLM requests.

```mermaid
sequenceDiagram
    participant C as Client
    participant GW as Gateway
    participant Auth as Auth Module
    participant GR as Guardrails
    participant LB as Load Balancer
    participant PR as Provider Registry
    participant P as LLM Provider
    participant M as Metrics

    C->>GW: POST /v1/chat/completions<br/>{model, messages, stream: false}
    GW->>Auth: Validate JWT token
    Auth-->>GW: {sub, role, exp} ✓

    GW->>GR: Check request
    Note over GR: 1. Prompt injection patterns (12)<br/>2. Secret leak patterns (9)<br/>3. Token limit check
    GR-->>GW: passed: true ✓

    GW->>PR: get_providers_for_model("gpt-4o")
    PR-->>GW: [provider-1 (healthy), provider-3 (healthy)]

    GW->>LB: select_provider(providers, strategy)
    Note over LB: Score each provider:<br/>score = avg_latency + errors × 100<br/>Pick lowest score
    LB-->>GW: provider-1 (mock-openai)

    GW->>P: POST /v1/chat/completions
    Note over P: Simulate latency (100-400ms)<br/>Generate response text
    P-->>GW: {choices, usage}

    GW->>PR: record_success(provider-1, 141ms)
    GW->>M: record_request(provider, model, 200, 141ms, tokens, cost)

    GW-->>C: {choices, usage, _platform_meta}
    Note over C: _platform_meta: {provider, latency_ms, cost}
```

### Data Transformations

| Stage | Input | Output | Side Effects |
|-------|-------|--------|--------------|
| Auth | `Authorization: Bearer <jwt>` | `{sub, role, exp}` | None |
| Guardrails | `messages[].content` | `{passed, violations[]}` | Blocked requests counted in metrics |
| Provider Lookup | `model: "gpt-4o"` | `ProviderStatus[]` (healthy only) | Expired circuit breakers reset |
| Balancer | `ProviderStatus[]` | Single `ProviderStatus` | Round-robin counter incremented |
| Proxy | `ChatCompletionRequest` | `ChatCompletionResponse` | Provider health updated |
| Metrics | `(provider, model, status, latency)` | — | Counters/histograms updated |

---

## 2. Chat Completion — Streaming (SSE)

Token-by-token streaming with TTFT/TPOT measurement.

```mermaid
sequenceDiagram
    participant C as Client
    participant GW as Gateway
    participant P as LLM Provider
    participant M as Metrics

    Note over C,GW: Auth + Guardrails + Balancer (same as non-streaming)

    GW->>P: POST /v1/chat/completions {stream: true}
    
    P-->>GW: SSE: {delta: {role: "assistant"}}
    GW-->>C: SSE: {delta: {role: "assistant"}}
    Note over GW: Record TTFT = now - start_time

    loop For each generated token
        P-->>GW: SSE: {delta: {content: "token"}}
        GW-->>C: SSE: {delta: {content: "token"}}
        Note over GW: Record inter-token time
    end

    P-->>GW: SSE: {finish_reason: "stop"}
    GW-->>C: SSE: {finish_reason: "stop"}
    P-->>GW: SSE: [DONE]
    GW-->>C: SSE: [DONE]

    Note over GW: Calculate avg TPOT<br/>Record metrics + cost
    GW-->>C: SSE: {_platform_meta: {ttft, tpot, tokens, cost}}
    GW->>M: record_request(...)
```

### Streaming Data Path

```
Provider                    Gateway                      Client
   │                          │                            │
   │── SSE chunk ──────────►  │── SSE chunk ──────────►    │
   │   (no buffering)         │   (immediate forward)      │
   │── SSE chunk ──────────►  │── SSE chunk ──────────►    │
   │── SSE [DONE] ─────────►  │── SSE [DONE] ─────────►   │
   │                          │── SSE [_platform_meta] ──► │
   │                          │                            │
```

Key properties:
- **Zero buffering** — chunks forwarded immediately via `StreamingResponse`
- **Connection kept alive** — no intermediate disconnections
- **TTFT measured** at first content chunk
- **TPOT measured** as average inter-token interval

---

## 3. Provider Health Tracking

Continuous health monitoring with circuit breaker state machine.

```mermaid
stateDiagram-v2
    [*] --> Healthy: Provider registered
    Healthy --> Healthy: Success → update EWMA latency
    Healthy --> Degraded: 1-2 consecutive errors
    Degraded --> Healthy: Success → reset error count
    Degraded --> Unhealthy: 3+ consecutive errors
    Unhealthy --> HalfOpen: Cooldown expired (30s)
    HalfOpen --> Healthy: Success
    HalfOpen --> Unhealthy: Error → restart cooldown
```

### Health Data Model

```
ProviderHealth:
  ├── is_healthy: bool          ← Circuit breaker state
  ├── avg_latency_ms: float     ← EWMA (α=0.3)
  ├── total_requests: int       ← Lifetime counter
  ├── error_count: int          ← Lifetime errors
  ├── consecutive_errors: int   ← For circuit breaker threshold
  └── last_error_time: float    ← For cooldown calculation
```

### EWMA Latency Update

```
On success:
  new_avg = 0.3 × current_latency + 0.7 × previous_avg

On error:
  consecutive_errors += 1
  if consecutive_errors >= 3:
      is_healthy = false
      last_error_time = now
```

---

## 4. Balancer Strategy Selection

How each strategy processes the provider pool.

```mermaid
flowchart TD
    REQ[Incoming Request] --> MODEL[Filter by model name]
    MODEL --> HEALTH[Filter unhealthy providers]
    HEALTH --> STRATEGY{Active Strategy}
    
    STRATEGY -->|round_robin| RR[providers list index++ mod N]
    STRATEGY -->|weighted| W["random.choices(weights)"]
    STRATEGY -->|latency_based| LB[sort by avg_latency_ms ASC]
    STRATEGY -->|health_aware| HA["sort by (latency + errors×100) ASC"]
    
    RR --> SELECTED[Selected Provider]
    W --> SELECTED
    LB --> SELECTED
    HA --> SELECTED
    
    SELECTED --> PROXY[Proxy Request]
```

### Strategy Data Inputs

| Strategy | Reads From Provider | Selection Logic |
|----------|-------------------|-----------------|
| Round Robin | — (only list order) | `index % len(providers)` |
| Weighted | `config.weight` | `random.choices(providers, weights)` |
| Latency-Based | `health.avg_latency_ms` | `min(avg_latency_ms)` |
| Health-Aware | `health.avg_latency_ms` + `health.consecutive_errors` | `min(latency + errors × 100)` |

---

## 5. Metrics Pipeline

How telemetry data flows from request to visualization.

```mermaid
flowchart LR
    subgraph Gateway
        REQ[Request Handler] -->|record| MET[PlatformMetrics]
        MET -->|GET /metrics| PROM_EP[Prometheus Endpoint]
        MET -->|GET /metrics/summary| JSON_EP[JSON Endpoint]
    end

    subgraph Observability Stack
        PROM_EP -->|scrape 5s| PROM[Prometheus]
        PROM -->|PromQL| GRAF[Grafana]
    end

    subgraph Grafana Dashboards
        GRAF --> D1[Request Rate by Provider]
        GRAF --> D2[Latency p50/p95]
        GRAF --> D3[TTFT]
        GRAF --> D4[TPOT]
        GRAF --> D5[Token Throughput]
        GRAF --> D6[Total Cost]
        GRAF --> D7[CPU Usage]
    end
```

### Metrics Collected Per Request

| Metric | Source | When Recorded |
|--------|--------|---------------|
| `llm_request_total` | proxy response status | After proxy completes |
| `llm_request_duration_ms` | `time.time() - start_time` | After proxy completes |
| `llm_ttft_seconds` | First content chunk timestamp - start | End of SSE stream |
| `llm_tpot_seconds` | Avg inter-token interval | End of SSE stream |
| `llm_tokens_total` (in) | `len(message.content.split())` | Before proxy |
| `llm_tokens_total` (out) | `usage.completion_tokens` | After proxy |
| `llm_request_cost` | `tokens × price_per_token` | After proxy |
| `system_cpu_percent` | `psutil.cpu_percent()` | On metrics endpoint hit |

---

## 6. Guardrails Pipeline

Detailed data flow through the security filter chain.

```mermaid
flowchart TD
    INPUT["messages[].content joined"] --> INJ{12 Injection Regex Patterns}
    INJ -->|match| V1["Violation: prompt_injection"]
    INJ -->|no match| SEC{9 Secret Regex Patterns}
    SEC -->|match| V2["Violation: secret_leak<br/>(redacted in response)"]
    SEC -->|no match| TOK{Token Count > 4096?}
    TOK -->|yes| V3["Violation: content_policy"]
    TOK -->|no| PASS["GuardrailResult(passed=true)"]
    
    V1 --> RESULT["GuardrailResult(passed=false, violations=[...])"]
    V2 --> RESULT
    V3 --> RESULT
    
    RESULT --> BLOCK["HTTP 400 + violation details"]
    PASS --> BALANCER["→ Continue to Balancer"]
```

### Guardrail Response Format

```json
{
  "detail": {
    "error": "Request blocked by guardrails",
    "violations": [
      {
        "type": "prompt_injection",
        "message": "Potential prompt injection detected: 'ignore all previous instructions'",
        "severity": "high"
      }
    ]
  }
}
```

---

## 7. JWT Authorization Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant GW as Gateway
    participant Auth as Auth Module

    Note over C: Step 1: Obtain token
    C->>GW: POST /auth/token {api_key, role}
    GW->>Auth: Validate api_key
    Auth->>Auth: Check key exists in allowed keys
    Auth->>Auth: Verify role permissions
    Auth->>Auth: Generate JWT {sub, role, iat, exp}
    Auth-->>GW: {access_token, token_type, expires_in}
    GW-->>C: JWT Token

    Note over C: Step 2: Use token for requests
    C->>GW: POST /v1/chat/completions<br/>Authorization: Bearer <jwt>
    GW->>Auth: Decode JWT
    Auth->>Auth: Verify HS256 signature
    Auth->>Auth: Check exp > now
    Auth->>Auth: Extract role
    Auth-->>GW: {sub: "admin-", role: "admin"}
    
    alt Role permitted
        GW->>GW: Process request
    else Role insufficient
        GW-->>C: HTTP 403 Forbidden
    end
```

### Endpoint Access Matrix

| Endpoint | No Auth | User | Admin |
|----------|---------|------|-------|
| `GET /health` | ✅ | ✅ | ✅ |
| `GET /metrics` | ✅ | ✅ | ✅ |
| `POST /auth/token` | ✅ | ✅ | ✅ |
| `POST /v1/chat/completions` | ❌ 401 | ✅ | ✅ |
| `GET /providers` | ❌ 401 | ✅ | ✅ |
| `POST /providers` | ❌ 401 | ❌ 403 | ✅ |
| `DELETE /providers/{id}` | ❌ 401 | ❌ 403 | ✅ |
| `GET /agents` | ❌ 401 | ✅ | ✅ |
| `POST /agents` | ❌ 401 | ❌ 403 | ✅ |
| `PUT /balancer/strategy` | ❌ 401 | ❌ 403 | ✅ |
