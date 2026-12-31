"""Text token accounting. Missing prices or usage must never become a free request."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .files import ProjectError

# Standard USD / one million text tokens (input, output, cached reads).
# Exact IDs only. See docs/model-comparison.md for sources and limitations.
PRICE_DATE = "2026-12-31"
PRICES: dict[str, dict[str, tuple[float, float, float]]] = {
    "openai": {
        "gpt-5.4": (2.5, 15, 0.25),
        "gpt-5.4-mini": (0.75, 4.5, 0.075),
        "gpt-5.4-nano": (0.2, 1.25, 0.02),
        "gpt-5": (1.25, 10, 0.125),
        "gpt-5-mini": (0.25, 2, 0.025),
        "gpt-4.1-mini": (0.4, 1.6, 0.1),
        "gpt-4o-mini": (0.15, 0.6, 0.075),
        "gpt-4o": (2.5, 10, 1.25),
    },
    "anthropic": {
        "claude-haiku-4-5": (1, 5, 0.1),
        "claude-sonnet-4-5": (3, 15, 0.3),
        "claude-sonnet-4-6": (3, 15, 0.3),
        "claude-opus-4-6": (5, 25, 0.5),
    },
    "gemini": {
        "gemini-3.5-flash-lite": (0.30, 2.50, 0.03),
        "gemini-3.1-flash-lite": (0.25, 1.5, 0.025),
        "gemini-2.5-flash-lite": (0.1, 0.4, 0.01),
    },
}


def _amount(value: object) -> bool:
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1_000_000
    )


def custom_prices(value: object) -> tuple[float, float] | None:
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 2 or not all(map(_amount, value)):
        raise ProjectError("입력·출력 단가는 100만 토큰당 0~1,000,000 USD로 모두 입력하세요.")
    return value[0], value[1]


def _count(value: Any) -> int:
    if type(value) is not int or not 0 <= value <= 1_000_000_000:
        raise ValueError
    return value


@dataclass(frozen=True)
class Usage:
    inputs: int | None = None
    outputs: int | None = None
    cached: int | None = None
    reported: float | None = None
    cache_write: int = 0

    @classmethod
    def read(cls, provider: str, response: dict) -> Usage:
        """Only retain numeric fields. Ignore malformed metadata without losing the answer."""
        usage = response.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        usd = usage.get("cost_usd", response.get("cost_usd"))
        reported = usd if provider == "compatible" and _amount(usd) else None
        try:
            cached = written = 0
            if provider == "ollama":
                inputs = _count(response["prompt_eval_count"])
                outputs = _count(response["eval_count"])
            elif provider == "gemini":
                usage = response["usageMetadata"]
                inputs = _count(usage["promptTokenCount"])
                cached = _count(usage.get("cachedContentTokenCount", 0))
                outputs = _count(usage["candidatesTokenCount"]) + _count(
                    usage.get("thoughtsTokenCount", 0)
                )
            elif provider == "anthropic":
                cached = _count(usage.get("cache_read_input_tokens", 0))
                written = _count(usage.get("cache_creation_input_tokens", 0))
                inputs = _count(usage["input_tokens"]) + cached + written
                outputs = _count(usage["output_tokens"])
            else:
                field = "input_tokens" if provider == "openai" else "prompt_tokens"
                inputs = _count(usage[field])
                outputs = _count(
                    usage["output_tokens" if provider == "openai" else "completion_tokens"]
                )
                details = usage.get(field + "_details")
                if details is not None:
                    cached = _count(details.get("cached_tokens", 0))
            if cached <= inputs:
                return cls(inputs, outputs, cached, reported, written)
        except (TypeError, ValueError, KeyError, AttributeError):
            pass
        return cls(reported=reported)

    def measure(self, provider: str, model: str, custom: tuple[float, float] | None) -> dict:
        price = PRICES.get(provider, {}).get(model)
        cost = None
        source = "unknown"
        if self.reported is not None:
            cost, source = self.reported, "reported"
        elif provider == "ollama" and custom is None:
            cost, source = 0.0, "local"
        elif self.inputs is not None and self.outputs is not None and (custom or price):
            if custom:
                price = (custom[0], custom[1], custom[0])
            if price and (not self.cache_write or custom):
                cached = self.cached or 0
                counts = (self.inputs - cached, self.outputs, cached)
                amount = sum(n * Decimal(str(rate)) for n, rate in zip(counts, price, strict=True))
                cost = float(amount / 1_000_000)
                source = "custom" if custom else "standard"
        return {
            "input_tokens": self.inputs,
            "output_tokens": self.outputs,
            "cached_tokens": self.cached,
            "cost_usd": cost,
            "cost_source": source,
        }
