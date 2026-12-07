import json

from fastapi import BackgroundTasks

from app import lambda_handler
from app.config import get_settings
from app.processor import Processor


def http_event(path: str) -> dict:
    """A Lambda Function URL (payload v2.0) event."""
    return {
        "version": "2.0", "routeKey": "$default", "rawPath": path, "rawQueryString": "",
        "headers": {"host": "abc.lambda-url.us-east-1.on.aws", "x-forwarded-proto": "https"},
        "requestContext": {"http": {"method": "GET", "path": path, "protocol": "HTTP/1.1", "sourceIp": "1.2.3.4",
                                    "userAgent": "test"}, "domainName": "abc.lambda-url.us-east-1.on.aws",
                           "requestId": "r1", "routeKey": "$default", "stage": "$default", "timeEpoch": 0},
        "isBase64Encoded": False,
    }


def test_http_event_served_by_fastapi():
    out = lambda_handler.handler(http_event("/health"), None)
    assert out["statusCode"] == 200
    assert json.loads(out["body"])["db"] is True


def test_internal_event_runs_processor(monkeypatch):
    seen = []

    class P:
        def run(self, request_id):
            seen.append(request_id)

    monkeypatch.setattr(lambda_handler, "get_processor", lambda: P())
    assert lambda_handler.handler({"docflow_task": "process_request", "request_id": "7"}, None)["ok"]
    assert seen == [7]


def test_lambda_dispatch_invokes_async_and_falls_back(monkeypatch):
    settings = get_settings().model_copy(update={"process_mode": "lambda"})
    proc = Processor(settings, storage=None, session_factory=None)
    ran = []
    monkeypatch.setattr(proc, "run", lambda rid: ran.append(rid))
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "docflow-api")

    calls = []

    class FakeLambda:
        def invoke(self, **kw):
            calls.append(kw)

    import boto3
    monkeypatch.setattr(boto3, "client", lambda name: FakeLambda())
    proc.dispatch(5, BackgroundTasks())
    assert calls[0]["InvocationType"] == "Event" and json.loads(calls[0]["Payload"])["request_id"] == 5
    assert ran == []

    class Broken:
        def invoke(self, **kw):
            raise RuntimeError("no permission")

    monkeypatch.setattr(boto3, "client", lambda name: Broken())
    proc.dispatch(6, BackgroundTasks())
    assert ran == [6]  # processed inline instead of being dropped
