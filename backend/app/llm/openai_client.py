import base64
import json
import time
from typing import Any

from openai import OpenAI

from app.llm.base import LLMResponse, Message, ToolCall, ToolSpec, Usage
from app.llm.pricing import cost_usd
from app.llm.retry import with_retries


class OpenAIClient:
    def __init__(self, model: str, api_key: str, timeout_s: float, max_retries: int):
        self.model = model
        self.name = f"openai:{model}"
        self.max_retries = max_retries
        self.client = OpenAI(api_key=api_key, timeout=timeout_s, max_retries=0)

    def _messages(self, system: str, messages: list[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for m in messages:
            if m.role == "assistant":
                msg: dict[str, Any] = {"role": "assistant", "content": m.text}
                if m.tool_calls:
                    msg["tool_calls"] = [
                        {"id": c.id, "type": "function",
                         "function": {"name": c.name, "arguments": json.dumps(c.args)}}
                        for c in m.tool_calls
                    ]
                out.append(msg)
            elif m.role == "tool":
                out.append({"role": "tool", "tool_call_id": m.tool_call_id,
                            "content": json.dumps(m.tool_result, default=str)})
            else:
                parts: list[dict[str, Any]] = []
                for a in m.attachments:
                    b64 = base64.b64encode(a.data).decode()
                    if a.mime_type == "application/pdf":
                        parts.append({"type": "file", "file": {"filename": "receipt.pdf",
                                                               "file_data": f"data:{a.mime_type};base64,{b64}"}})
                    else:
                        parts.append({"type": "image_url", "image_url": {"url": f"data:{a.mime_type};base64,{b64}"}})
                if m.text:
                    parts.append({"type": "text", "text": m.text})
                out.append({"role": "user", "content": parts})
        return out

    def generate(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
        force_tool: bool = False,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {"model": self.model, "messages": self._messages(system, messages),
                                  "temperature": temperature}
        if tools:
            kwargs["tools"] = [{"type": "function", "function": {
                "name": t.name, "description": t.description, "parameters": t.parameters}} for t in tools]
            kwargs["tool_choice"] = "required" if force_tool else "auto"
        if json_schema:
            kwargs["response_format"] = {"type": "json_schema",
                                         "json_schema": {"name": "output", "schema": json_schema}}
        start = time.perf_counter()
        resp = with_retries(lambda: self.client.chat.completions.create(**kwargs), attempts=self.max_retries)
        latency = int((time.perf_counter() - start) * 1000)
        msg = resp.choices[0].message
        calls = []
        for tc in msg.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {"_invalid_json": tc.function.arguments}
            calls.append(ToolCall(id=tc.id, name=tc.function.name, args=args))
        usage = Usage(resp.usage.prompt_tokens if resp.usage else 0, resp.usage.completion_tokens if resp.usage else 0)
        return LLMResponse(text=msg.content, tool_calls=calls, usage=usage, model=self.model, latency_ms=latency,
                           cost_usd=cost_usd(self.model, usage.input_tokens, usage.output_tokens))
