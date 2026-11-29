from types import SimpleNamespace

import anthropic
import pytest

from pa_review.config import Settings
from pa_review.errors import LLMError
from pa_review.llm_client import AnthropicClient


class FakeSDK:
    """Stands in for anthropic.Anthropic; records the request, never touches the network."""

    def __init__(self, response=None, error: Exception | None = None):
        self.calls: list[dict] = []
        self._response, self._error = response, error
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return self._response


def response(content, stop_reason="end_turn"):
    return SimpleNamespace(content=content, stop_reason=stop_reason)


def tool_block(name="t", data=None):
    return SimpleNamespace(type="tool_use", name=name, input={"a": 1} if data is None else data)


def client(sdk) -> AnthropicClient:
    return AnthropicClient(Settings(anthropic_api_key="x", model="m", max_tokens=123), sdk=sdk)


def test_call_tool_forces_tool_and_uses_temperature_zero():
    sdk = FakeSDK(response([tool_block()]))
    assert client(sdk).call_tool("sys", "usr", "t", {"type": "object"}) == {"a": 1}
    call = sdk.calls[0]
    assert call["temperature"] == 0
    assert call["max_tokens"] == 123
    assert call["model"] == "m"
    assert call["tool_choice"] == {"type": "tool", "name": "t"}
    assert call["tools"][0]["input_schema"] == {"type": "object"}
    assert call["messages"] == [{"role": "user", "content": "usr"}]


def test_call_tool_without_tool_use_raises():
    sdk = FakeSDK(response([SimpleNamespace(type="text", text="hi")]))
    with pytest.raises(LLMError):
        client(sdk).call_tool("s", "u", "t", {})


def test_truncated_output_raises():
    sdk = FakeSDK(response([tool_block()], stop_reason="max_tokens"))
    with pytest.raises(LLMError, match="truncated"):
        client(sdk).call_tool("s", "u", "t", {})


def test_api_errors_become_llm_error_without_leaking_message():
    err = anthropic.APIError("patient John Doe leaked", request=None, body=None)
    with pytest.raises(LLMError) as info:
        client(FakeSDK(error=err)).complete("s", "patient John Doe")
    assert "APIError" in str(info.value)
    assert "John" not in str(info.value)


def test_complete_returns_text_and_rejects_empty():
    ok = FakeSDK(response([SimpleNamespace(type="text", text=" hello ")]))
    assert client(ok).complete("s", "u") == "hello"
    empty = FakeSDK(response([SimpleNamespace(type="text", text="  ")]))
    with pytest.raises(LLMError):
        client(empty).complete("s", "u")


def test_settings_do_not_expose_api_key_in_repr():
    assert "secret-key" not in repr(Settings(anthropic_api_key="secret-key"))
