from dataclasses import dataclass, field

from pydantic import ValidationError

from app.extraction.schema import ReceiptExtraction
from app.llm.base import Attachment, LLMClient, LLMError, Message, Usage
from app.llm.schema_utils import inline_refs
from app.prompts import load_prompt
from app.tracing import NOOP_TRACER, Tracer

SCHEMA = inline_refs(ReceiptExtraction.model_json_schema())


@dataclass
class ExtractionOutcome:
    fields: ReceiptExtraction | None
    model: str
    attempts: int = 0
    error: str | None = None
    usage: Usage = field(default_factory=Usage)
    cost_usd: float = 0.0
    latency_ms: int = 0


def extract_receipt(client: LLMClient, data: bytes, mime_type: str, *, prompt_version: str,
                    tracer: Tracer = NOOP_TRACER) -> ExtractionOutcome:
    """Read a receipt into ReceiptExtraction. Retries once on invalid output."""
    system = load_prompt(prompt_version)
    base = [Message(role="user", text="Extract this receipt.", attachments=[Attachment(data, mime_type)])]
    messages = list(base)
    out = ExtractionOutcome(fields=None, model=client.name)
    for attempt in (1, 2):
        out.attempts = attempt
        with tracer.observe("extract_receipt", as_type="generation", model=client.name, version=prompt_version,
                            metadata={"attempt": attempt, "mime_type": mime_type}) as gen:
            try:
                resp = client.generate(system=system, messages=messages, json_schema=SCHEMA)
            except LLMError as exc:
                gen.update(level="ERROR", status_message=str(exc))
                out.error = f"Model call failed: {exc}"
                return out
            out.usage += resp.usage
            out.cost_usd = round(out.cost_usd + resp.cost_usd, 6)
            out.latency_ms += resp.latency_ms
            gen.update(output=resp.text, usage_details={"input": resp.usage.input_tokens,
                                                        "output": resp.usage.output_tokens},
                       cost_details={"total": resp.cost_usd})
            try:
                out.fields = ReceiptExtraction.model_validate_json(resp.text or "")
                out.error = None
                return out
            except ValidationError as exc:
                out.error = f"Invalid extraction output: {exc.errors(include_url=False)[:5]}"
                gen.update(level="WARNING", status_message=out.error)
                messages = base + [Message(role="assistant", text=resp.text or ""),
                                   Message(role="user", text=f"That output was invalid ({out.error}). "
                                           "Return only JSON that matches the schema.")]
    return out
