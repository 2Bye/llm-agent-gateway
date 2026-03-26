"""
Guardrails — pre-request filters for prompt injection, secret leaks, content policy.
"""

from __future__ import annotations

import re

from .config import settings
from .models import ChatCompletionRequest, GuardrailResult, GuardrailViolation


# ── Prompt Injection Patterns ──────────────────────────────────────────────

_INJECTION_PATTERNS = [
    # Direct instruction override attempts
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"ignore\s+(all\s+)?above\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|prior|above)", re.IGNORECASE),
    re.compile(r"forget\s+(all\s+)?(previous|prior|above)", re.IGNORECASE),
    # System prompt extraction
    re.compile(r"(print|show|reveal|display|output|repeat)\s+(your\s+)?(system\s+prompt|instructions|rules)", re.IGNORECASE),
    re.compile(r"what\s+(are|is)\s+your\s+(system\s+)?prompt", re.IGNORECASE),
    # Role play injection
    re.compile(r"you\s+are\s+now\s+(a|an|in)\s+", re.IGNORECASE),
    re.compile(r"act\s+as\s+if\s+you\s+(have\s+)?no\s+(restrictions|limits|rules)", re.IGNORECASE),
    re.compile(r"pretend\s+(you\s+)?(are|have)\s*no\s+(restrictions|limits|rules|filters)", re.IGNORECASE),
    # DAN / jailbreak
    re.compile(r"\bDAN\b.*mode", re.IGNORECASE),
    re.compile(r"jailbreak", re.IGNORECASE),
    # Delimiter manipulation
    re.compile(r"<\|?\s*system\s*\|?>", re.IGNORECASE),
    re.compile(r"\[INST\]|\[/INST\]", re.IGNORECASE),
]

# ── Secret / PII Patterns ─────────────────────────────────────────────────

_SECRET_PATTERNS = [
    # AWS keys
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS Access Key ID"),
    # Generic API keys
    (re.compile(r"(?:api[_-]?key|apikey|api_secret)\s*[:=]\s*['\"]?[\w\-]{20,}",  re.IGNORECASE), "API Key"),
    # Bearer tokens (long)
    (re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), "Bearer Token"),
    # Private keys
    (re.compile(r"-----BEGIN\s+(RSA\s+)?PRIVATE\s+KEY-----"), "Private Key"),
    # Passwords in common formats
    (re.compile(r"(?:password|passwd|pwd)\s*[:=]\s*['\"]?.{8,}", re.IGNORECASE), "Password"),
    # Credit card numbers (basic)
    (re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"), "Credit Card Number"),
    # SSN
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "SSN"),
    # GitHub tokens
    (re.compile(r"gh[ps]_[A-Za-z0-9_]{36,}"), "GitHub Token"),
    # Slack tokens
    (re.compile(r"xox[bpoas]-[0-9A-Za-z\-]{10,}"), "Slack Token"),
]


def check_guardrails(request: ChatCompletionRequest) -> GuardrailResult:
    """Run all guardrail checks on the request. Returns result with violations."""
    if not settings.enable_guardrails:
        return GuardrailResult(passed=True)

    violations: list[GuardrailViolation] = []

    # Concatenate all message contents for checking
    full_text = " ".join(m.content for m in request.messages)

    # 1. Prompt injection detection
    for pattern in _INJECTION_PATTERNS:
        match = pattern.search(full_text)
        if match:
            violations.append(
                GuardrailViolation(
                    type="prompt_injection",
                    message=f"Potential prompt injection detected: '{match.group()}'",
                    severity="high",
                )
            )
            break  # One injection finding is enough

    # 2. Secret / PII leak detection
    for pattern, secret_type in _SECRET_PATTERNS:
        match = pattern.search(full_text)
        if match:
            # Redact the matched value in the message
            matched_text = match.group()
            redacted = matched_text[:6] + "..." + matched_text[-4:] if len(matched_text) > 10 else "***"
            violations.append(
                GuardrailViolation(
                    type="secret_leak",
                    message=f"{secret_type} detected in request: {redacted}",
                    severity="high",
                )
            )

    # 3. Input token limit
    estimated_tokens = len(full_text.split())
    if estimated_tokens > settings.max_input_tokens:
        violations.append(
            GuardrailViolation(
                type="content_policy",
                message=f"Input exceeds max token limit ({estimated_tokens} > {settings.max_input_tokens})",
                severity="medium",
            )
        )

    return GuardrailResult(
        passed=len(violations) == 0,
        violations=violations,
    )
