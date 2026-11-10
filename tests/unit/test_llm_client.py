"""Tests for OpenAI-compatible JSON LLM client."""

import json
from unittest.mock import MagicMock, patch

from src.llm_client import LlmClient, LlmError


def _http_response(payload: dict) -> MagicMock:
    mock_response = MagicMock()
    mock_response.read.return_value = json.dumps(payload).encode()
    mock_response.__enter__ = MagicMock(return_value=mock_response)
    mock_response.__exit__ = MagicMock(return_value=False)
    return mock_response


class TestLlmClient:
    @patch("src.llm_client.urllib.request.urlopen")
    def test_complete_json_parses_message_content(self, mock_urlopen):
        mock_urlopen.return_value = _http_response(
            {
                "choices": [
                    {
                        "message": {
                            "content": '{"action":"approve","confidence":0.91,"reason":"ok","removal_reason_id":null}'
                        }
                    }
                ]
            }
        )
        client = LlmClient(api_url="https://api.x.ai/v1/chat/completions", api_key="xai-test")
        data = client.complete_json(prompt="review this", model="grok-4-fast")
        assert data["action"] == "approve"
        assert data["confidence"] == 0.91

        request = mock_urlopen.call_args.args[0]
        body = json.loads(request.data.decode())
        assert body["model"] == "grok-4-fast"
        assert body["response_format"]["type"] == "json_object"
        assert "Authorization" in request.headers
        assert request.headers["Authorization"] == "Bearer xai-test"

    @patch("src.llm_client.urllib.request.urlopen")
    def test_complete_json_unwraps_fenced_content(self, mock_urlopen):
        mock_urlopen.return_value = _http_response(
            {
                "choices": [
                    {
                        "message": {
                            "content": '```json\n{"action":"flag","confidence":0.4,"reason":"borderline"}\n```'
                        }
                    }
                ]
            }
        )
        data = LlmClient(api_url="https://example/v1/chat/completions", api_key="k").complete_json(
            prompt="x", model="m"
        )
        assert data["action"] == "flag"

    @patch("src.llm_client.urllib.request.urlopen")
    def test_complete_json_raises_on_http_failure(self, mock_urlopen):
        from urllib.error import URLError

        mock_urlopen.side_effect = URLError("boom")
        client = LlmClient(api_url="https://api.x.ai/v1/chat/completions", api_key="k")
        try:
            client.complete_json(prompt="x", model="m")
            assert False, "expected LlmError"
        except LlmError as exc:
            assert "boom" in str(exc).lower() or "error" in str(exc).lower()
