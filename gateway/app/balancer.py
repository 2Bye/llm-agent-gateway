"""
LLM Load Balancer — multiple routing strategies.

Strategies:
  - round_robin: cycles through healthy providers
  - weighted: probabilistic selection by static weights
  - latency_based: picks provider with lowest EWMA latency
  - health_aware: latency_based + circuit breaker (default)
"""

from __future__ import annotations

import random
import threading
from abc import ABC, abstractmethod

from .models import ProviderStatus, BalancingStrategy


class Strategy(ABC):
    @abstractmethod
    def select(self, providers: list[ProviderStatus]) -> ProviderStatus | None:
        ...


class RoundRobinStrategy(Strategy):
    def __init__(self):
        self._index = 0
        self._lock = threading.Lock()

    def select(self, providers: list[ProviderStatus]) -> ProviderStatus | None:
        if not providers:
            return None
        with self._lock:
            idx = self._index % len(providers)
            self._index += 1
        return providers[idx]


class WeightedStrategy(Strategy):
    def select(self, providers: list[ProviderStatus]) -> ProviderStatus | None:
        if not providers:
            return None
        weights = [p.config.weight for p in providers]
        total = sum(weights)
        if total == 0:
            return random.choice(providers)
        return random.choices(providers, weights=weights, k=1)[0]


class LatencyBasedStrategy(Strategy):
    def select(self, providers: list[ProviderStatus]) -> ProviderStatus | None:
        if not providers:
            return None
        # Sort by average latency, pick lowest
        # Providers with 0 latency (no data yet) get high priority to explore
        def sort_key(p: ProviderStatus) -> float:
            lat = p.health.avg_latency_ms
            return lat if lat > 0 else 0.0  # Untested providers get top priority
        sorted_providers = sorted(providers, key=sort_key)
        return sorted_providers[0]


class HealthAwareStrategy(Strategy):
    """Latency-based with health awareness (uses circuit breaker from registry)."""

    def __init__(self):
        self._latency = LatencyBasedStrategy()

    def select(self, providers: list[ProviderStatus]) -> ProviderStatus | None:
        # Providers are already filtered for health in registry.get_providers_for_model()
        # Additional: prefer providers with fewer errors
        if not providers:
            return None
        # Score = avg_latency + penalty for recent errors
        def score(p: ProviderStatus) -> float:
            lat = p.health.avg_latency_ms if p.health.avg_latency_ms > 0 else 50.0
            error_penalty = p.health.consecutive_errors * 100
            return lat + error_penalty
        sorted_providers = sorted(providers, key=score)
        return sorted_providers[0]


class LoadBalancer:
    """Selects a provider for a given model using the configured strategy."""

    def __init__(self):
        self._strategies: dict[str, Strategy] = {
            BalancingStrategy.ROUND_ROBIN: RoundRobinStrategy(),
            BalancingStrategy.WEIGHTED: WeightedStrategy(),
            BalancingStrategy.LATENCY_BASED: LatencyBasedStrategy(),
            BalancingStrategy.HEALTH_AWARE: HealthAwareStrategy(),
        }
        self._current_strategy: str = BalancingStrategy.HEALTH_AWARE

    @property
    def strategy_name(self) -> str:
        return self._current_strategy

    def set_strategy(self, strategy: str):
        if strategy in self._strategies:
            self._current_strategy = strategy

    def select_provider(
        self, providers: list[ProviderStatus], strategy: str | None = None
    ) -> ProviderStatus | None:
        s = strategy or self._current_strategy
        impl = self._strategies.get(s)
        if impl is None:
            impl = self._strategies[BalancingStrategy.ROUND_ROBIN]
        return impl.select(providers)


# Singleton
load_balancer = LoadBalancer()
