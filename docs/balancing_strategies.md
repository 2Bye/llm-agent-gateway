# Balancing Strategies: Comparison

## Overview

The platform supports 4 request routing strategies for LLM providers. Strategies can be switched on the fly via the API (`PUT /balancer/strategy`).

## Strategies

### 1. Round Robin
**Algorithm:** cyclic iteration through healthy providers.

| Characteristic | Value |
|---------------|-------|
| Complexity | O(1) |
| Fairness | Even distribution |
| Adaptiveness | None |
| When to use | Providers with equal performance |

**Pros:** simplicity, predictability, even load.
**Cons:** does not account for latency/load differences.

### 2. Weighted
**Algorithm:** probabilistic selection based on static weights (`weight` in provider config).

| Characteristic | Value |
|---------------|-------|
| Complexity | O(N) |
| Fairness | Proportional to weights |
| Adaptiveness | None (static weights) |
| When to use | Providers with different capacity/price |

**Pros:** allows routing more traffic to cheaper/more powerful providers.
**Cons:** does not react to real-time changes.

### 3. Latency-Based
**Algorithm:** selects the provider with the lowest average latency (EWMA — Exponentially Weighted Moving Average).

| Characteristic | Value |
|---------------|-------|
| Complexity | O(N log N) |
| Fairness | Adaptive |
| Adaptiveness | High |
| When to use | Minimizing latency for the user |

**EWMA Formula:**
```
avg_latency = α × current_latency + (1 - α) × prev_avg_latency
```
α = 0.3 (configurable via `PLATFORM_LATENCY_EWMA_ALPHA`)

**Pros:** automatically adapts to current performance.
**Cons:** may overload the fastest provider (thundering herd).

### 4. Health-Aware (default)
**Algorithm:** latency-based + error penalty + Circuit Breaker.

| Characteristic | Value |
|---------------|-------|
| Complexity | O(N log N) |
| Fairness | Adaptive + resilient |
| Adaptiveness | Very high |
| When to use | Production |

**Scoring formula:**
```
score = avg_latency_ms + (consecutive_errors × 100)
```

**Circuit Breaker:**
- **Threshold:** 3 consecutive errors → provider disabled
- **Cooldown:** 30 seconds → provider returns for a retry
- Tracked: HTTP 5xx, timeouts, connection errors

**Pros:** best resilience, automatic recovery.
**Cons:** more complex logic, parameters require tuning.

## Comparison Table

| Criterion | Round Robin | Weighted | Latency-Based | Health-Aware |
|-----------|-------------|----------|---------------|--------------|
| Simplicity | ★★★★★ | ★★★★ | ★★★ | ★★ |
| Adaptiveness | ★ | ★ | ★★★★ | ★★★★★ |
| Fault tolerance | ★★ | ★★ | ★★★ | ★★★★★ |
| Latency minimization | ★★ | ★★ | ★★★★★ | ★★★★ |
| Load evenness | ★★★★★ | ★★★★ | ★★ | ★★★ |
| Recommended for production | | | | ✅ |

## Recommendation

For production environments, **Health-Aware** strategy is recommended:
- Automatically adapts to current provider performance
- Circuit Breaker protects against cascading failures
- Error penalty gradually removes unstable providers from rotation
- Cooldown allows providers to recover without manual intervention
