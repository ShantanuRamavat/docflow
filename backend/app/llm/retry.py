import logging
import random
import time
from collections.abc import Callable
from typing import TypeVar

from app.llm.base import LLMError

log = logging.getLogger(__name__)
T = TypeVar("T")

RETRYABLE_MARKERS = ("429", "500", "502", "503", "504", "timeout", "timed out", "unavailable",
                     "resource_exhausted", "rate limit", "overloaded", "connection")


def is_retryable(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if isinstance(status, int):
        return status == 429 or status >= 500
    text = f"{type(exc).__name__} {exc}".lower()
    return any(m in text for m in RETRYABLE_MARKERS)


def with_retries[T](fn: Callable[[], T], *, attempts: int, base_delay: float = 1.0) -> T:
    """Call fn, retrying transient failures with exponential backoff and jitter."""
    last: Exception | None = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - provider SDKs raise many types
            last = exc
            if i == attempts - 1 or not is_retryable(exc):
                break
            delay = base_delay * (2**i) + random.uniform(0, 0.5)
            log.warning("LLM call failed (%s); retry %d in %.1fs", exc, i + 1, delay)
            time.sleep(delay)
    raise LLMError(str(last)) from last
