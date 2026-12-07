"""AWS Lambda entry point.

HTTP requests arrive from the Function URL and are served by FastAPI through Mangum. Receipt processing
arrives as an asynchronous self-invocation ({"docflow_task": "process_request", "request_id": N}) so the
upload returns immediately and the work isn't frozen when the HTTP response is sent. A Function URL event
always has the HTTP event shape, so callers can't forge the internal event over HTTP."""

import logging
from typing import Any

from mangum import Mangum

from app.main import app
from app.processor import get_processor

log = logging.getLogger("docflow.lambda")
_http = Mangum(app, lifespan="off")


def handler(event: dict[str, Any], context: Any) -> Any:
    if isinstance(event, dict) and event.get("docflow_task") == "process_request":
        request_id = int(event["request_id"])
        log.info("processing request %s", request_id)
        get_processor().run(request_id)
        return {"ok": True, "request_id": request_id}
    return _http(event, context)
