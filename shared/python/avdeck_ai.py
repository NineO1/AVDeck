"""Dependency-free client for AVDeck's optional shared AI broker."""

from __future__ import annotations

import json
import os
import socket


class AVDeckAIError(RuntimeError):
    """Raised when AVDeck AI assistance is unavailable."""


class AVDeckAIClient:
    """Request user-approved AI work through the Hub-owned broker."""

    def __init__(
        self,
        app_id: str,
        host: str | None = None,
        port: int | None = None,
        timeout: float = 190,
    ) -> None:
        self.app_id = app_id
        self.host = host or os.environ.get("AVDECK_AI_HOST", "")
        raw_port = port or os.environ.get("AVDECK_AI_PORT")
        self.port = int(raw_port) if raw_port else 0
        self.timeout = timeout

    def status(self) -> dict:
        return self._request({"action": "status"})

    def chat(
        self,
        operation: str,
        prompt: str,
        *,
        system: str | None = None,
    ) -> str:
        payload = {
            "action": "chat",
            "appId": self.app_id,
            "operation": operation,
            "prompt": prompt,
        }
        if system:
            payload["system"] = system
        response = self._request(payload)
        content = response.get("content")
        if not isinstance(content, str) or not content.strip():
            raise AVDeckAIError("AVDeck returned an empty AI response")
        return content.strip()

    def _request(self, payload: dict) -> dict:
        if not self.host or not self.port:
            raise AVDeckAIError(
                "Shared AI is unavailable. Launch this app from AVDeck."
            )
        request = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
        try:
            with socket.create_connection(
                (self.host, self.port), timeout=self.timeout
            ) as connection:
                connection.settimeout(self.timeout)
                connection.sendall(request)
                response = b""
                while b"\n" not in response:
                    chunk = connection.recv(4096)
                    if not chunk:
                        break
                    response += chunk
                    if len(response) > 256 * 1024:
                        raise AVDeckAIError("AI broker response is too large")
        except OSError as exc:
            raise AVDeckAIError(f"Could not reach the AVDeck AI broker: {exc}") from exc
        try:
            parsed = json.loads(response.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AVDeckAIError("AVDeck AI broker returned invalid JSON") from exc
        if not isinstance(parsed, dict):
            raise AVDeckAIError("AVDeck AI broker returned an invalid response")
        if parsed.get("error"):
            raise AVDeckAIError(str(parsed["error"]))
        return parsed
