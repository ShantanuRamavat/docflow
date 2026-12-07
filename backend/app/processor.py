import json
import logging
import os
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.db import SessionLocal
from app.extraction.schema import ReceiptExtraction
from app.llm.base import LLMClient, LLMError, LLMResponse
from app.llm.factory import build_client
from app.models import AuditEvent, Request
from app.pipeline import PipelineOptions, process_request, run_review
from app.storage import Storage, get_storage
from app.tracing import Tracer

log = logging.getLogger(__name__)


class UnavailableClient:
    """Stands in for a model that is not configured; every call fails, so the request goes to the treasurer."""

    def __init__(self, name: str, reason: str):
        self.name, self.reason = name, reason

    def generate(self, **_: Any) -> LLMResponse:
        raise LLMError(self.reason)


class Processor:
    def __init__(self, settings: Settings, storage: Storage, session_factory: sessionmaker[Session],
                 tracer: Tracer | None = None, extractor: LLMClient | None = None, agent: LLMClient | None = None):
        self.settings, self.storage, self.session_factory = settings, storage, session_factory
        self.tracer = tracer or Tracer(settings)
        self._extractor, self._agent = extractor, agent

    @property
    def extractor(self) -> LLMClient:
        if self._extractor is None:
            try:
                self._extractor = build_client(self.settings.extraction_model, self.settings)
            except Exception as exc:  # noqa: BLE001
                log.warning("extraction model unavailable: %s", exc)
                self._extractor = UnavailableClient(self.settings.extraction_model, f"Extraction model unavailable: {exc}")
        return self._extractor

    @property
    def agent(self) -> LLMClient:
        if self._agent is None:
            try:
                self._agent = build_client(self.settings.agent_model, self.settings)
            except Exception as exc:  # noqa: BLE001
                log.warning("agent model unavailable (%s); using the rules-only heuristic agent", exc)
                self._agent = build_client("heuristic", self.settings)
        return self._agent

    def options(self) -> PipelineOptions:
        return PipelineOptions.from_settings(self.settings, self.tracer)

    def dispatch(self, request_id: int, background: BackgroundTasks) -> None:
        """Start processing a request according to PROCESS_MODE."""
        mode = self.settings.process_mode
        if mode == "lambda" and os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
            try:
                import boto3

                boto3.client("lambda").invoke(
                    FunctionName=os.environ["AWS_LAMBDA_FUNCTION_NAME"], InvocationType="Event",
                    Payload=json.dumps({"docflow_task": "process_request", "request_id": request_id}).encode())
                return
            except Exception as exc:  # noqa: BLE001 - fall back to processing inline, never drop the request
                log.warning("async self-invoke failed (%s); processing inline", exc)
                mode = "sync"
        if mode in ("sync", "lambda"):
            self.run(request_id)
        else:
            background.add_task(self.run, request_id)

    def run(self, request_id: int) -> None:
        with self.session_factory() as db:
            process_request(db, request_id, extractor=self.extractor, agent=self.agent, storage=self.storage,
                            opts=self.options())

    def rereview(self, request_id: int, fields: ReceiptExtraction) -> None:
        """Re-run the agent after a treasurer corrected the extracted fields."""
        with self.session_factory() as db:
            req = db.get(Request, request_id)
            if req is None:
                return
            run = run_review(db, req, fields, self.agent, self.options())
            db.add(AuditEvent(org_id=req.org_id, action="agent_run", entity="request", entity_id=req.id,
                              details_json={"decision": run.decision, "after_manual_correction": True}))
            db.commit()
        self.tracer.flush()


_processor: Processor | None = None


def get_processor() -> Processor:
    global _processor
    if _processor is None:
        _processor = Processor(get_settings(), get_storage(), SessionLocal)
    return _processor
