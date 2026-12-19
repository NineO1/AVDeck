"""Optional shared AI client and localhost broker for AVDeck apps."""

from __future__ import annotations

import json
import socketserver
import threading
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from .config_manager import get_config_manager
from .secret_store import SecretStore, SecretStoreError
from ..utils.logger import get_logger


logger = get_logger(__name__)
MAX_REQUEST_BYTES = 256 * 1024
PERFORMANCE_OPTIONS = {
    "efficient": {"num_ctx": 4096, "num_predict": 1024},
    "balanced": {"num_ctx": 8192, "num_predict": 2048},
    "quality": {"num_ctx": 16384, "num_predict": 4096},
}


class AIServiceError(RuntimeError):
    """Raised when an optional AI request is unavailable or invalid."""


class AIService:
    """Execute optional Ollama or OpenAI-compatible requests for AVDeck apps."""

    def __init__(
        self,
        opener: Any | None = None,
        secret_store: SecretStore | None = None,
    ) -> None:
        self._config_manager = get_config_manager()
        self._opener = opener or build_opener()
        self._secrets = secret_store or SecretStore()
        self._slots = threading.BoundedSemaphore(1)
        self._slot_limit = 1
        self._slot_lock = threading.Lock()

    def status(self) -> dict[str, Any]:
        config = self._config()
        result = {
            "available": False,
            "enabled": bool(config["enabled"]),
            "provider": config["provider"],
            "model": config["model"],
        }
        if not config["enabled"]:
            return result
        try:
            if config["provider"] == "ollama":
                data = self._request_json(
                    f"{config['endpoint'].rstrip('/')}/api/tags",
                    timeout=min(10, config["performance"]["timeoutSeconds"]),
                )
                names = {item.get("name") for item in data.get("models", [])}
                result["available"] = config["model"] in names
                result["availableModels"] = sorted(
                    name for name in names if isinstance(name, str)
                )
            else:
                result["available"] = bool(self._api_key(config))
        except (AIServiceError, SecretStoreError):
            logger.warning("Optional AI provider is not currently available")
        return result

    def chat(
        self,
        app_id: str,
        operation: str,
        prompt: str,
        *,
        system: str | None = None,
    ) -> str:
        config = self._config()
        if not config["enabled"]:
            raise AIServiceError("Optional AI assistance is disabled in AVDeck")
        if not prompt.strip():
            raise AIServiceError("AI prompt cannot be empty")
        task_group = "captiona" if app_id == "captiona" else "general"
        task = config["tasks"].get(task_group, config["tasks"]["general"])
        if operation not in task["allowedOperations"]:
            raise AIServiceError(
                f"Operation {operation!r} is not enabled for {app_id}"
            )
        model = task.get("model") or config["model"]
        slots = self._request_slots(
            config["performance"]["maxConcurrentRequests"]
        )

        if not slots.acquire(
            blocking=True,
            timeout=config["performance"]["timeoutSeconds"],
        ):
            raise AIServiceError("AI request budget is currently busy")
        try:
            if config["provider"] == "ollama":
                return self._ollama_chat(config, model, prompt, system)
            return self._openai_chat(config, model, prompt, system)
        finally:
            slots.release()

    def _ollama_chat(
        self,
        config: dict[str, Any],
        model: str,
        prompt: str,
        system: str | None,
    ) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        performance = config["performance"]
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "keep_alive": performance["keepAlive"],
            "options": PERFORMANCE_OPTIONS[performance["profile"]],
        }
        data = self._request_json(
            f"{config['endpoint'].rstrip('/')}/api/chat",
            payload,
            performance["timeoutSeconds"],
        )
        content = data.get("message", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            raise AIServiceError("Ollama returned an empty response")
        return content.strip()

    def _openai_chat(
        self,
        config: dict[str, Any],
        model: str,
        prompt: str,
        system: str | None,
    ) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        api_key = self._api_key(config)
        if not api_key:
            raise AIServiceError("No API key is stored for the configured provider")
        data = self._request_json(
            f"{config['endpoint'].rstrip('/')}/chat/completions",
            {
                "model": model,
                "messages": messages,
                "stream": False,
            },
            config["performance"]["timeoutSeconds"],
            {"Authorization": f"Bearer {api_key}"},
        )
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise AIServiceError("AI provider returned an invalid response") from exc
        if not isinstance(content, str) or not content.strip():
            raise AIServiceError("AI provider returned an empty response")
        return content.strip()

    def _api_key(self, config: dict[str, Any]) -> str | None:
        return self._secrets.get(config["apiKeyName"])

    def _request_json(
        self,
        url: str,
        payload: dict[str, Any] | None = None,
        timeout: int = 30,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        body = (
            json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if payload is not None
            else None
        )
        request = Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            response = self._opener.open(request, timeout=timeout)
            try:
                raw = response.read(MAX_REQUEST_BYTES + 1)
            finally:
                response.close()
        except HTTPError as exc:
            raise AIServiceError(
                f"AI provider returned HTTP {exc.code}"
            ) from exc
        except URLError as exc:
            raise AIServiceError(f"Could not reach AI provider: {exc}") from exc
        if len(raw) > MAX_REQUEST_BYTES:
            raise AIServiceError("AI provider response is too large")
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AIServiceError("AI provider returned invalid JSON") from exc
        if not isinstance(parsed, dict):
            raise AIServiceError("AI provider returned an invalid response")
        return parsed

    def _config(self) -> dict[str, Any]:
        return self._config_manager.load_config("ai")

    def _request_slots(self, maximum: int) -> threading.BoundedSemaphore:
        with self._slot_lock:
            if maximum != self._slot_limit:
                self._slots = threading.BoundedSemaphore(maximum)
                self._slot_limit = maximum
            return self._slots


class _BrokerHandler(socketserver.StreamRequestHandler):
    service: AIService

    def handle(self) -> None:
        raw = self.rfile.readline(MAX_REQUEST_BYTES + 1)
        try:
            if len(raw) > MAX_REQUEST_BYTES:
                raise AIServiceError("AI request is too large")
            request = json.loads(raw.decode("utf-8-sig"))
            if request.get("action") == "status":
                response = self.service.status()
            elif request.get("action") == "chat":
                response = {
                    "content": self.service.chat(
                        str(request["appId"]),
                        str(request["operation"]),
                        str(request["prompt"]),
                        system=(
                            str(request["system"])
                            if request.get("system")
                            else None
                        ),
                    )
                }
            else:
                raise AIServiceError("Unsupported AI broker action")
        except (AIServiceError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            response = {"error": str(exc)}
        self.wfile.write(
            json.dumps(response, ensure_ascii=False).encode("utf-8") + b"\n"
        )


class AIBrokerServer:
    """Local socket bridge so every independent app uses the same budget."""

    def __init__(self, service: AIService, host: str, port: int) -> None:
        self._service = service
        self._host = host
        self._port = port
        self._server: socketserver.ThreadingTCPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        handler = type(
            "ConfiguredAIHandler",
            (_BrokerHandler,),
            {"service": self._service},
        )
        class ReusableThreadingTCPServer(socketserver.ThreadingTCPServer):
            allow_reuse_address = True

        server = ReusableThreadingTCPServer(
            (self._host, self._port), handler
        )
        server.daemon_threads = True
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever,
            name="avdeck-ai-broker",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=5)
