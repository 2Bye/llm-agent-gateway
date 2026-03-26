# Agent Platform

An agent platform for registering A2A agents, connecting LLM providers, intelligent request routing, and telemetry collection.

## Features

- **LLM Load Balancer** — round-robin, weighted, latency-based, health-aware (circuit breaker)
- **Streaming Proxy** — SSE streaming through proxy without breaking connections
- **A2A Agent Registry** — CRUD for Agent Cards (name, description, methods)
- **Dynamic Provider Registration** — URL, price per token, rate limits, priority
- **JWT Authorization** — admin/user roles, token-based access
- **Guardrails** — prompt-injection detection, secret leak prevention
- **Observability** — Prometheus metrics (p50/p95 latency, TTFT, TPOT, tokens, cost, CPU)
- **Grafana Dashboards** — 7 monitoring panels
- **MLflow** — agent tracing
- **Load Testing** — Locust scenarios (steady, burst, guardrails)

## Quick Start

```bash
# Install dependencies
pip install -r gateway/requirements.txt
pip install -r mock_providers/requirements.txt

# Start providers
MODEL_NAME=gpt-4o python -m uvicorn mock_providers.app.main:app --port 8001 &
MODEL_NAME=claude-3-sonnet python -m uvicorn mock_providers.app.main:app --port 8002 &

# Start gateway
python -m uvicorn gateway.app.main:app --port 8000

# Run tests
python -m pytest tests/ -v
```

## Docker Compose

```bash
docker compose up -d --build
```

## Documentation

- [Platform Overview](docs/overview.md)
- [Architecture](docs/architecture.md)
- [API Reference](docs/api.md)
- [Deployment Guide](docs/deployment.md)
- [Testing Report](docs/testing_report.md)
- [Balancing Strategies](docs/balancing_strategies.md)
- [Level 1 Details](docs/level1_details.md)
- [Level 2 Details](docs/level2_details.md)
- [Level 3 Details](docs/level3_details.md)

## Project Structure

```
├── gateway/           # API Gateway + Load Balancer
├── mock_providers/    # Mock LLM Providers
├── tests/             # Unit Tests
├── loadtest/          # Load Tests (Locust)
├── docs/              # Documentation
├── prometheus/        # Prometheus Config
├── grafana/           # Grafana Dashboards
├── otel-collector/    # OpenTelemetry Collector
├── mlflow/            # MLflow Tracking Server
└── docker-compose.yml
```
