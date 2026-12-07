"""Thin Langfuse wrapper. Tracing must never break a request, so every Langfuse call is guarded."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from app.config import Settings

log = logging.getLogger(__name__)


class _Obs:
    def __init__(self, inner: Any = None):
        self.inner = inner

    def update(self, **kwargs: Any) -> None:
        if self.inner is None:
            return
        try:
            self.inner.update(**kwargs)
        except Exception as exc:  # noqa: BLE001
            log.debug("langfuse update failed: %s", exc)


class Tracer:
    def __init__(self, settings: Settings | None = None):
        self.client = None
        if settings and settings.langfuse_public_key and settings.langfuse_secret_key:
            try:
                from langfuse import Langfuse

                self.client = Langfuse(public_key=settings.langfuse_public_key,
                                       secret_key=settings.langfuse_secret_key,
                                       base_url=settings.langfuse_host, environment=settings.env)
            except Exception as exc:  # noqa: BLE001
                log.warning("Langfuse disabled: %s", exc)

    @property
    def enabled(self) -> bool:
        return self.client is not None

    @contextmanager
    def observe(self, name: str, as_type: str = "span", **kwargs: Any) -> Iterator[_Obs]:
        cm = None
        obs = _Obs()
        if self.client is not None:
            try:
                cm = self.client.start_as_current_observation(name=name, as_type=as_type, **kwargs)
                obs = _Obs(cm.__enter__())
            except Exception as exc:  # noqa: BLE001
                log.debug("langfuse start failed: %s", exc)
                cm = None
        try:
            yield obs
        finally:
            if cm is not None:
                try:
                    cm.__exit__(None, None, None)
                except Exception:  # noqa: BLE001
                    pass

    def flush(self) -> None:
        if self.client is not None:
            try:
                self.client.flush()
            except Exception:  # noqa: BLE001
                pass


NOOP_TRACER = Tracer(None)
