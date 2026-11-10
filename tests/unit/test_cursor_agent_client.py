"""Tests for cursor-agent JSON completions (ask mode, no Taskling poll)."""

from unittest.mock import MagicMock, patch

from src.llm_client import LlmClient, LlmError


class TestCursorAgentFallback:
    @patch("src.llm_client.subprocess.run")
    def test_uses_cursor_agent_when_no_http_key(self, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='```json\n{"action":"remove","confidence":0.88,"reason":"beginner"}\n```',
            stderr="",
        )
        client = LlmClient(api_url="https://api.x.ai/v1/chat/completions", api_key="")
        data = client.complete_json(prompt="review this post", model="composer-2.5-fast")
        assert data["action"] == "remove"
        cmd = mock_run.call_args.args[0]
        assert cmd[0].endswith("cursor-agent") or cmd[0] == "cursor-agent"
        assert "--print" in cmd or "-p" in cmd
        assert "ask" in cmd
        assert "composer-2.5-fast" in cmd
        assert "--trust" in cmd or "--force" in cmd or "-f" in cmd
        assert mock_run.call_args.kwargs["timeout"] <= 60

    @patch("src.llm_client.subprocess.run")
    def test_cursor_agent_timeout_raises_llm_error(self, mock_run):
        import subprocess

        mock_run.side_effect = subprocess.TimeoutExpired(cmd="cursor-agent", timeout=45)
        client = LlmClient(api_key="")
        try:
            client.complete_json(prompt="x", model="m")
            assert False, "expected LlmError"
        except LlmError as exc:
            assert "timed out" in str(exc).lower()
