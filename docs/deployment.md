# Deployment Guide

## Quick Start (Without Docker)

### Requirements
- Python 3.12+
- pip

### 1. Install Dependencies

```bash
pip install -r gateway/requirements.txt
pip install -r mock_providers/requirements.txt
```

### 2. Start Mock Providers

```bash
# Provider 1: GPT-4o
MODEL_NAME=gpt-4o PROVIDER_NAME=mock-openai LATENCY_MIN_MS=100 LATENCY_MAX_MS=400 \
  python -m uvicorn mock_providers.app.main:app --port 8001 &

# Provider 2: Claude-3-Sonnet
MODEL_NAME=claude-3-sonnet PROVIDER_NAME=mock-anthropic LATENCY_MIN_MS=150 LATENCY_MAX_MS=600 \
  python -m uvicorn mock_providers.app.main:app --port 8002 &

# Provider 3: GPT-4o Replica
MODEL_NAME=gpt-4o PROVIDER_NAME=mock-openai-replica LATENCY_MIN_MS=200 LATENCY_MAX_MS=500 \
  python -m uvicorn mock_providers.app.main:app --port 8003 &
```

### 3. Start the Gateway

```bash
python -m uvicorn gateway.app.main:app --port 8000
```

### 4. Verify

```bash
# Health check
curl http://localhost:8000/health

# Get token
TOKEN=$(curl -s -X POST http://localhost:8000/auth/token \
  -H 'Content-Type: application/json' \
  -d '{"api_key":"admin-key-12345","role":"admin"}' | \
  python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# Chat completion
curl -X POST http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"model":"gpt-4o","messages":[{"role":"user","content":"Hello"}]}'
```

---

## Docker Compose (Full Stack)

```bash
docker compose up -d --build
```

Services:
| Service | Port | Description |
|---------|------|-------------|
| gateway | 8000 | API Gateway |
| provider-openai | 8001 | Mock GPT-4o |
| provider-anthropic | 8002 | Mock Claude-3-Sonnet |
| provider-replica | 8003 | Mock GPT-4o Replica |
| otel-collector | 4317/4318 | OpenTelemetry Collector |
| prometheus | 9090 | Prometheus |
| grafana | 3000 | Grafana (admin/admin) |
| mlflow | 5000 | MLflow Tracking |

---

## Running Tests

### Unit Tests
```bash
python -m pytest tests/test_platform.py -v
```

### Load Testing
```bash
pip install locust
locust -f loadtest/locustfile.py --headless -u 50 -r 10 --run-time 60s --host http://localhost:8000
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `PLATFORM_JWT_SECRET` | `super-secret-key-...` | JWT signing secret |
| `PLATFORM_ADMIN_API_KEY` | `admin-key-12345` | Admin API key |
| `PLATFORM_USER_API_KEY` | `user-key-67890` | User API key |
| `PLATFORM_DEFAULT_STRATEGY` | `health_aware` | Balancing strategy |
| `PLATFORM_ENABLE_GUARDRAILS` | `true` | Enable guardrails |
| `PLATFORM_CIRCUIT_BREAKER_THRESHOLD` | `3` | Errors before disabling |
| `PLATFORM_CIRCUIT_BREAKER_COOLDOWN` | `30` | Cooldown seconds |
| `PLATFORM_MAX_INPUT_TOKENS` | `4096` | Max input token limit |
| `PLATFORM_ENABLE_OTEL` | `false` | Enable OTel exporter |
| `PLATFORM_ENABLE_MLFLOW` | `false` | Enable MLflow |
