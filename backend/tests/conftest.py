import json
import os
import tempfile
import time
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="docflow-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["LOCAL_STORAGE_DIR"] = str(_tmp / "uploads")
os.environ["PROCESS_MODE"] = "sync"
os.environ["API_JWT_SECRET"] = "test-secret-test-secret-test-secret-123"
os.environ["LANGFUSE_PUBLIC_KEY"] = ""
os.environ["LANGFUSE_SECRET_KEY"] = ""

import jwt  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.llm.base import LLMResponse, Usage  # noqa: E402
from app.llm.heuristic import HeuristicClient  # noqa: E402
from app.main import app  # noqa: E402
from app.processor import Processor, get_processor  # noqa: E402
from app.storage import get_storage  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n"


class FakeVision:
    """Reads the receipt JSON embedded after the PNG header of a fake upload."""

    name = "fake:vision"

    def generate(self, *, messages, json_schema=None, **_):
        data = messages[0].attachments[0].data
        text = data.split(b"JSON:", 1)[1].decode() if b"JSON:" in data else "not json"
        return LLMResponse(text=text, tool_calls=[], usage=Usage(100, 50), model="fake", latency_ms=1, cost_usd=0.001)


def fake_receipt(**fields) -> bytes:
    base = {"vendor": "Pizza Palace", "date": "2026-11-20", "receipt_number": "A1", "subtotal": 40.0, "tax": 4.0,
            "tip": None, "total": 44.0, "currency": "USD", "payment_method": "visa",
            "line_items": [{"description": "2 large pizzas", "amount": 40.0, "item_type": "food"}]}
    base.update(fields)
    return PNG + b"JSON:" + json.dumps(base).encode()


def token(email: str, name: str = "Test User") -> dict:
    s = get_settings()
    t = jwt.encode({"email": email, "name": name, "aud": s.api_jwt_audience, "exp": int(time.time()) + 300},
                   s.api_jwt_secret, algorithm="HS256")
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def client():
    proc = Processor(get_settings(), get_storage(), SessionLocal, extractor=FakeVision(), agent=HeuristicClient())
    app.dependency_overrides[get_processor] = lambda: proc
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def db():
    with SessionLocal() as s:
        yield s
