import time
import uuid
from typing import Any

from google import genai
from google.genai import types

from app.llm.base import LLMResponse, Message, ToolCall, ToolSpec, Usage
from app.llm.pricing import cost_usd
from app.llm.retry import with_retries


class GeminiClient:
    def __init__(self, model: str, api_key: str, timeout_s: float, max_retries: int):
        self.model = model
        self.name = f"gemini:{model}"
        self.max_retries = max_retries
        self.client = genai.Client(
            api_key=api_key, http_options=types.HttpOptions(timeout=int(timeout_s * 1000), api_version="v1beta")
        )

    def _contents(self, messages: list[Message]) -> list[types.Content]:
        out: list[types.Content] = []
        for m in messages:
            if m.role == "assistant":
                if m.raw is not None:
                    out.append(m.raw)
                    continue
                parts = [types.Part.from_text(text=m.text)] if m.text else []
                parts += [types.Part.from_function_call(name=c.name, args=c.args) for c in m.tool_calls]
                out.append(types.Content(role="model", parts=parts))
            elif m.role == "tool":
                part = types.Part.from_function_response(
                    name=m.tool_name or "", response={"result": m.tool_result}, id=m.tool_call_id
                )
                # consecutive tool results go in one user turn
                if out and out[-1].role == "user" and out[-1].parts and out[-1].parts[0].function_response:
                    out[-1].parts.append(part)
                else:
                    out.append(types.Content(role="user", parts=[part]))
            else:
                parts = [types.Part.from_bytes(data=a.data, mime_type=a.mime_type) for a in m.attachments]
                if m.text:
                    parts.append(types.Part.from_text(text=m.text))
                out.append(types.Content(role="user", parts=parts))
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
        cfg: dict[str, Any] = {"system_instruction": system, "temperature": temperature,
                               "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True)}
        if tools:
            cfg["tools"] = [types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.parameters)
                for t in tools
            ])]
            if force_tool:
                cfg["tool_config"] = types.ToolConfig(
                    function_calling_config=types.FunctionCallingConfig(mode=types.FunctionCallingConfigMode.ANY)
                )
        if json_schema:
            cfg["response_mime_type"] = "application/json"
            cfg["response_json_schema"] = json_schema
        config = types.GenerateContentConfig(**cfg)
        contents = self._contents(messages)

        start = time.perf_counter()
        resp = with_retries(
            lambda: self.client.models.generate_content(model=self.model, contents=contents, config=config),
            attempts=self.max_retries,
        )
        latency = int((time.perf_counter() - start) * 1000)

        calls = [
            ToolCall(id=fc.id or uuid.uuid4().hex[:12], name=fc.name or "", args=dict(fc.args or {}))
            for fc in (resp.function_calls or [])
        ]
        um = resp.usage_metadata
        usage = Usage(
            input_tokens=(um.prompt_token_count or 0) if um else 0,
            output_tokens=((um.candidates_token_count or 0) + (um.thoughts_token_count or 0)) if um else 0,
        )
        raw = resp.candidates[0].content if resp.candidates else None
        text = None
        if raw and raw.parts:
            text = "".join(p.text for p in raw.parts if p.text and not p.thought) or None
        return LLMResponse(text=text, tool_calls=calls, usage=usage, model=self.model, latency_ms=latency,
                           raw=raw, cost_usd=cost_usd(self.model, usage.input_tokens, usage.output_tokens))
