# Agent Platform Architecture

## Overview

The platform consists of the following components:

```
┌──────────────────────────────────────────────────────┐
│                      Clients                         │
└──────────────────────┬───────────────────────────────┘
                       │ HTTP / SSE
┌──────────────────────▼───────────────────────────────┐
│              API Gateway (FastAPI :8000)              │
│  ┌──────────┐ ┌───────────┐ ┌───────────────────┐   │
│  │ JWT Auth │ │ Guardrails│ │ LLM Load Balancer │   │
│  └──────────┘ └───────────┘ └─────────┬─────────┘   │
│  ┌──────────────────┐  ┌──────────────┤             │
│  │ Agent Registry   │  │ Provider     │             │
│  │ (A2A Cards)      │  │ Registry     │             │
│  └──────────────────┘  └──────────────┘             │
│  ┌──────────────────────────────────────┐            │
│  │ Metrics (OTel + Prometheus export)   │            │
│  └──────────────────────────────────────┘            │
└──────────┬───────────────────────┬───────────────────┘
           │                       │
     ┌─────▼─────┐          ┌─────▼─────┐
     │ Provider 1│          │ Provider N│
     │ (Mock LLM)│   ...    │ (Mock LLM)│
     │ :8001     │          │ :800N     │
     └───────────┘          └───────────┘
```

## Components

### 1. API Gateway (`gateway/`)
Central entry point. Accepts all requests, verifies authorization, applies guardrails, routes to providers, collects metrics.

**Modules:**
| Module | Purpose |
|--------|---------|
| `main.py` | FastAPI application, routes, lifespan |
| `balancer.py` | 4 balancing strategies |
| `providers.py` | Provider registry + circuit breaker |
| `proxy.py` | SSE streaming proxy, TTFT/TPOT |
| `agents.py` | A2A Agent Registry |
| `auth.py` | JWT authorization |
| `guardrails.py` | Prompt-injection and secret leak filters |
| `metrics.py` | Metrics + Prometheus export |
| `models.py` | Pydantic schemas |
| `config.py` | Settings via environment variables |

### 2. Mock LLM Providers (`mock_providers/`)
OpenAI-compatible mock services with configurable latency, error probability, and token generation speed. Support streaming (SSE) and non-streaming modes.

### 3. Observability Stack
- **OpenTelemetry Collector** — receives OTLP, exports to Prometheus
- **Prometheus** — scrapes metrics from gateway and OTel collector
- **Grafana** — 7 dashboards (request rate, latency, TTFT, TPOT, tokens, cost, CPU)
- **MLflow** — agent and LLM tracing

### 4. Load Balancer Strategies

```mermaid
graph LR
    REQ[Request] --> MODEL{By Model}
    MODEL --> POOL[Provider Pool]
    POOL --> STRAT{Strategy}
    STRAT -->|round_robin| RR[Round Robin]
    STRAT -->|weighted| W[Weighted Selection]
    STRAT -->|latency_based| LB[Lowest Latency]
    STRAT -->|health_aware| HA[Health-Aware + Circuit Breaker]
```

### 5. Guardrails Pipeline

```mermaid
graph LR
    REQ[Request] --> INJ{Prompt Injection?}
    INJ -->|Yes| BLOCK[400 Blocked]
    INJ -->|No| SEC{Secrets/PII?}
    SEC -->|Yes| BLOCK
    SEC -->|No| TOK{Token Limit?}
    TOK -->|Exceeded| BLOCK
    TOK -->|OK| PASS[→ Balancer]
```

### 6. Circuit Breaker

After N consecutive errors (5xx/timeout), a provider is temporarily removed from the pool. After a cooldown period, the provider is re-added for a retry.

Parameters (env):
- `PLATFORM_CIRCUIT_BREAKER_THRESHOLD=3`
- `PLATFORM_CIRCUIT_BREAKER_COOLDOWN=30` (seconds)
