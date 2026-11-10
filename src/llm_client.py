"""OpenAI-compatible JSON client, with cursor-agent ask-mode fallback."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from typing import Optional

from src.claude_session import extract_json_block

DEFAULT_API_URL = "https://api.x.ai/v1/chat/completions"
# Cheap/fast first; Grok 4.6 only on escalation. Avoid Taskling chat/send.
DEFAULT_CHEAP_MODEL = "composer-2.5-fast"
DEFAULT_ESCALATE_MODEL = "cursor-grok-4.6-medium"
CURSOR_AGENT_TIMEOUT = 45


class LlmError(RuntimeError):
    """Raised when the decision API cannot return JSON."""


class LlmClient:
    def __init__(
        self,
        api_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: int = 30,
    ):
        self.api_url = api_url or os.getenv("DECISION_API_URL") or DEFAULT_API_URL
        self.api_key = api_key if api_key is not None else os.getenv("DECISION_API_KEY", "")
        self.timeout = timeout

    def complete_json(self, prompt: str, model: str) -> dict:
        if self.api_key:
            return self._complete_http(prompt, model)
        return self._complete_cursor_agent(prompt, model)

    def _complete_http(self, prompt: str, model: str) -> dict:
        payload = json.dumps(
            {
                "model": model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are a subreddit moderator. Reply with a single JSON object only."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
            }
        ).encode("utf-8")

        request = urllib.request.Request(
            self.api_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise LlmError(str(exc.reason) if getattr(exc, "reason", None) else str(exc)) from exc

        try:
            content = raw["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LlmError(f"Unexpected LLM response: {raw!r}") from exc

        return _parse_json_content(content)

    def _complete_cursor_agent(self, prompt: str, model: str) -> dict:
        """Ask-mode print: JSON only, 45s cap — no Taskling chat-state polling."""
        binary = shutil.which("cursor-agent") or os.path.expanduser("~/.local/bin/cursor-agent")
        if not os.path.isfile(binary) and shutil.which("cursor-agent") is None:
            raise LlmError("DECISION_API_KEY unset and cursor-agent not found")

        wrapped = (
            "Do not use tools. Do not inspect files. Reply with a single JSON object only.\n\n"
            + prompt
        )
        cmd = [
            binary,
            "--print",
            "--mode",
            "ask",
            "--output-format",
            "text",
            "--trust",
            "--force",
            "--model",
            model,
            wrapped,
        ]
        try:
            completed = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=CURSOR_AGENT_TIMEOUT,
                cwd="/tmp",
            )
        except subprocess.TimeoutExpired as exc:
            raise LlmError("cursor-agent timed out waiting for a JSON decision") from exc

        if completed.returncode != 0:
            err = (completed.stderr or completed.stdout or "cursor-agent failed").strip()
            raise LlmError(err[:500])

        return _parse_json_content(completed.stdout or "")


def _parse_json_content(content: str) -> dict:
    data = extract_json_block(content)
    if data is not None:
        return data
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise LlmError("LLM did not return JSON") from exc
    if not isinstance(parsed, dict):
        raise LlmError("LLM JSON was not an object")
    return parsed
