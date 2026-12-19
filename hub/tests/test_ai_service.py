import io
import json
import sys
import unittest
from pathlib import Path


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.ai_service import AIService, AIServiceError


class Response(io.BytesIO):
    pass


class Opener:
    def __init__(self, payloads: list[dict]) -> None:
        self.payloads = payloads
        self.requests = []

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        return Response(json.dumps(self.payloads.pop(0)).encode())


class Config:
    def __init__(self, config: dict) -> None:
        self.config = config

    def load_config(self, name: str) -> dict:
        if name != "ai":
            raise ValueError(name)
        return self.config


class Secret:
    def get(self, name: str):
        return None


class AIServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = {
            "enabled": True,
            "provider": "ollama",
            "endpoint": "http://127.0.0.1:11434",
            "model": "qwen3:8b",
            "apiKeyName": "ai-provider",
            "performance": {
                "profile": "balanced",
                "maxConcurrentRequests": 1,
                "timeoutSeconds": 180,
                "keepAlive": "0",
            },
            "tasks": {
                "captiona": {
                    "model": "qwen3:8b",
                    "allowedOperations": ["polish-srt", "translate"],
                },
                "general": {
                    "model": "qwen3:8b",
                    "allowedOperations": ["explain-error"],
                },
            },
        }

    def _service(self, opener):
        service = AIService(opener=opener, secret_store=Secret())
        service._config_manager = Config(self.config)
        return service

    def test_disabled_service_does_not_call_provider(self) -> None:
        self.config["enabled"] = False
        opener = Opener([])
        service = self._service(opener)

        self.assertFalse(service.status()["available"])
        self.assertEqual(opener.requests, [])

    def test_ollama_status_checks_configured_model(self) -> None:
        opener = Opener(
            [{"models": [{"name": "qwen3:8b"}, {"name": "gemma3:4b"}]}]
        )

        status = self._service(opener).status()

        self.assertTrue(status["available"])
        self.assertEqual(status["model"], "qwen3:8b")

    def test_captiona_polish_uses_model_budget(self) -> None:
        opener = Opener(
            [{"message": {"content": '{"cues": []}'}}]
        )
        service = self._service(opener)

        response = service.chat(
            "captiona", "polish-srt", "Return JSON only."
        )

        self.assertEqual(response, '{"cues": []}')
        request, timeout = opener.requests[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["keep_alive"], "0")
        self.assertEqual(payload["options"]["num_ctx"], 8192)
        self.assertEqual(timeout, 180)

    def test_general_app_cannot_request_captiona_operation(self) -> None:
        service = self._service(Opener([]))

        with self.assertRaisesRegex(AIServiceError, "not enabled"):
            service.chat("isola", "polish-srt", "clean this")


if __name__ == "__main__":
    unittest.main()
