"""Provider-neutral message and client types used by the custom agent loop."""

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema for the arguments


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class Attachment:
    data: bytes
    mime_type: str


@dataclass
class Message:
    role: Literal["user", "assistant", "tool"]
    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    # role == "tool": the result of one call
    tool_call_id: str | None = None
    tool_name: str | None = None
    tool_result: Any = None
    attachments: list[Attachment] = field(default_factory=list)
    # Provider-native assistant content, replayed as-is (e.g. Gemini thought signatures).
    raw: Any = None


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(self.input_tokens + other.input_tokens, self.output_tokens + other.output_tokens)


@dataclass
class LLMResponse:
    text: str | None
    tool_calls: list[ToolCall]
    usage: Usage
    model: str
    latency_ms: int
    raw: Any = None
    cost_usd: float = 0.0


class LLMError(Exception):
    """Raised when a model call fails after retries."""


class LLMClient(Protocol):
    name: str  # "provider:model"

    def generate(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
        force_tool: bool = False,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse: ...
