"""
OpenTelemetry metrics and tracing setup.

Exports:
  - llm_request_total (counter)
  - llm_request_duration (histogram) → p50, p95
  - llm_ttft_seconds (histogram)
  - llm_tpot_seconds (histogram)
  - llm_tokens_total (counter)
  - llm_request_cost (counter)
  - system_cpu_usage (gauge)
"""

from __future__ import annotations

import time
import threading

import psutil

from .config import settings

# ── Lightweight metrics (always available, no OTel dependency required) ──

class PlatformMetrics:
    """In-process metrics collector. Also exports to Prometheus if OTel is enabled."""

    def __init__(self):
        self._lock = threading.Lock()
        self._request_count: dict[str, int] = {}                # key: provider:model:status
        self._latencies: list[float] = []                       # all latencies in ms
        self._ttft_values: list[float] = []                     # TTFT in seconds
        self._tpot_values: list[float] = []                     # TPOT in seconds
        self._token_counts: dict[str, int] = {"input": 0, "output": 0}
        self._total_cost: float = 0.0
        self._start_time = time.time()

    def record_request(
        self,
        provider_name: str,
        model: str,
        status_code: int,
        latency_ms: float,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost: float = 0.0,
        ttft: float | None = None,
        tpot: float | None = None,
    ):
        key = f"{provider_name}:{model}:{status_code}"
        with self._lock:
            self._request_count[key] = self._request_count.get(key, 0) + 1
            self._latencies.append(latency_ms)
            self._token_counts["input"] += input_tokens
            self._token_counts["output"] += output_tokens
            self._total_cost += cost
            if ttft is not None:
                self._ttft_values.append(ttft)
            if tpot is not None:
                self._tpot_values.append(tpot)

    def get_summary(self) -> dict:
        with self._lock:
            latencies = sorted(self._latencies) if self._latencies else [0]
            ttft_vals = sorted(self._ttft_values) if self._ttft_values else [0]
            tpot_vals = sorted(self._tpot_values) if self._tpot_values else [0]

            def percentile(arr: list[float], p: float) -> float:
                if not arr:
                    return 0.0
                idx = int(len(arr) * p / 100)
                idx = min(idx, len(arr) - 1)
                return round(arr[idx], 3)

            return {
                "uptime_seconds": round(time.time() - self._start_time, 1),
                "total_requests": sum(self._request_count.values()),
                "requests_by_key": dict(self._request_count),
                "latency_ms": {
                    "p50": percentile(latencies, 50),
                    "p95": percentile(latencies, 95),
                    "p99": percentile(latencies, 99),
                    "avg": round(sum(latencies) / len(latencies), 3) if latencies else 0,
                },
                "ttft_seconds": {
                    "p50": percentile(ttft_vals, 50),
                    "p95": percentile(ttft_vals, 95),
                    "count": len(self._ttft_values),
                },
                "tpot_seconds": {
                    "p50": percentile(tpot_vals, 50),
                    "p95": percentile(tpot_vals, 95),
                    "count": len(self._tpot_values),
                },
                "tokens": dict(self._token_counts),
                "total_cost": round(self._total_cost, 6),
                "system": {
                    "cpu_percent": psutil.cpu_percent(interval=None),
                    "memory_percent": psutil.virtual_memory().percent,
                },
            }

    def get_prometheus_text(self) -> str:
        """Export metrics in Prometheus text exposition format."""
        lines: list[str] = []
        summary = self.get_summary()

        # Request count by provider:model:status
        lines.append("# HELP llm_request_total Total LLM requests")
        lines.append("# TYPE llm_request_total counter")
        for key, count in summary["requests_by_key"].items():
            parts = key.split(":")
            if len(parts) == 3:
                provider, model, status = parts
                lines.append(
                    f'llm_request_total{{provider="{provider}",model="{model}",status="{status}"}} {count}'
                )

        # Latency
        lines.append("# HELP llm_request_duration_ms Request latency in milliseconds")
        lines.append("# TYPE llm_request_duration_ms gauge")
        lines.append(f'llm_request_duration_ms{{quantile="0.5"}} {summary["latency_ms"]["p50"]}')
        lines.append(f'llm_request_duration_ms{{quantile="0.95"}} {summary["latency_ms"]["p95"]}')
        lines.append(f'llm_request_duration_ms{{quantile="0.99"}} {summary["latency_ms"]["p99"]}')

        # TTFT
        lines.append("# HELP llm_ttft_seconds Time to first token")
        lines.append("# TYPE llm_ttft_seconds gauge")
        lines.append(f'llm_ttft_seconds{{quantile="0.5"}} {summary["ttft_seconds"]["p50"]}')
        lines.append(f'llm_ttft_seconds{{quantile="0.95"}} {summary["ttft_seconds"]["p95"]}')

        # TPOT
        lines.append("# HELP llm_tpot_seconds Time per output token")
        lines.append("# TYPE llm_tpot_seconds gauge")
        lines.append(f'llm_tpot_seconds{{quantile="0.5"}} {summary["tpot_seconds"]["p50"]}')
        lines.append(f'llm_tpot_seconds{{quantile="0.95"}} {summary["tpot_seconds"]["p95"]}')

        # Tokens
        lines.append("# HELP llm_tokens_total Total tokens processed")
        lines.append("# TYPE llm_tokens_total counter")
        lines.append(f'llm_tokens_total{{direction="input"}} {summary["tokens"]["input"]}')
        lines.append(f'llm_tokens_total{{direction="output"}} {summary["tokens"]["output"]}')

        # Cost
        lines.append("# HELP llm_request_cost_total Total cost of LLM requests")
        lines.append("# TYPE llm_request_cost_total counter")
        lines.append(f'llm_request_cost_total {summary["total_cost"]}')

        # System
        lines.append("# HELP system_cpu_percent System CPU usage")
        lines.append("# TYPE system_cpu_percent gauge")
        lines.append(f'system_cpu_percent {summary["system"]["cpu_percent"]}')
        lines.append("# HELP system_memory_percent System memory usage")
        lines.append("# TYPE system_memory_percent gauge")
        lines.append(f'system_memory_percent {summary["system"]["memory_percent"]}')

        return "\n".join(lines) + "\n"


# Singleton
platform_metrics = PlatformMetrics()
