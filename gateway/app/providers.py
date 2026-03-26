"""
LLM Provider Registry — manages provider configs and health tracking.
"""

from __future__ import annotations

import time
import threading

from .config import settings
from .models import ProviderConfig, ProviderHealth, ProviderStatus


class ProviderRegistry:
    """Thread-safe in-memory registry of LLM providers with health tracking."""

    def __init__(self):
        self._providers: dict[str, ProviderConfig] = {}
        self._health: dict[str, ProviderHealth] = {}
        self._lock = threading.Lock()

    # ── CRUD ───────────────────────────────────────────────────────────

    def register(self, config: ProviderConfig) -> ProviderConfig:
        with self._lock:
            self._providers[config.id] = config
            self._health[config.id] = ProviderHealth(provider_id=config.id)
        return config

    def unregister(self, provider_id: str) -> bool:
        with self._lock:
            if provider_id in self._providers:
                del self._providers[provider_id]
                self._health.pop(provider_id, None)
                return True
        return False

    def get(self, provider_id: str) -> ProviderStatus | None:
        with self._lock:
            cfg = self._providers.get(provider_id)
            if cfg is None:
                return None
            return ProviderStatus(config=cfg, health=self._health[provider_id])

    def list_all(self) -> list[ProviderStatus]:
        with self._lock:
            return [
                ProviderStatus(config=cfg, health=self._health[cfg.id])
                for cfg in self._providers.values()
                if cfg.is_active
            ]

    # ── Provider lookup by model ───────────────────────────────────────

    def get_providers_for_model(self, model: str) -> list[ProviderStatus]:
        """Return all active, healthy providers that serve the given model."""
        now = time.time()
        result = []
        with self._lock:
            for cfg in self._providers.values():
                if not cfg.is_active:
                    continue
                if model not in cfg.models:
                    continue
                health = self._health[cfg.id]
                # Check circuit breaker
                if not health.is_healthy:
                    if (
                        health.last_error_time
                        and (now - health.last_error_time) > settings.circuit_breaker_cooldown
                    ):
                        # Cooldown expired — let it try again
                        health.is_healthy = True
                        health.consecutive_errors = 0
                    else:
                        continue
                result.append(ProviderStatus(config=cfg, health=health))
        return result

    # ── Health updates ─────────────────────────────────────────────────

    def record_success(self, provider_id: str, latency_ms: float):
        with self._lock:
            h = self._health.get(provider_id)
            if h is None:
                return
            h.total_requests += 1
            h.consecutive_errors = 0
            h.is_healthy = True
            # EWMA latency
            alpha = settings.latency_ewma_alpha
            if h.avg_latency_ms == 0:
                h.avg_latency_ms = latency_ms
            else:
                h.avg_latency_ms = alpha * latency_ms + (1 - alpha) * h.avg_latency_ms

    def record_error(self, provider_id: str):
        with self._lock:
            h = self._health.get(provider_id)
            if h is None:
                return
            h.total_requests += 1
            h.error_count += 1
            h.consecutive_errors += 1
            h.last_error_time = time.time()
            if h.consecutive_errors >= settings.circuit_breaker_threshold:
                h.is_healthy = False


# Singleton
provider_registry = ProviderRegistry()
