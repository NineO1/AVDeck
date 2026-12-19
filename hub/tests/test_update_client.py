import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.update_client import (
    UpdateClient,
    UpdateClientError,
)


class Response(io.BytesIO):
    def __init__(self, content: bytes, url: str) -> None:
        super().__init__(content)
        self._url = url

    def geturl(self) -> str:
        return self._url


class OpenerStub:
    def __init__(self, responses: dict[str, bytes]) -> None:
        self.responses = responses
        self.requests: list[object] = []

    def open(self, request: object, timeout: int) -> Response:
        self.requests.append(request)
        url = request.full_url
        return Response(self.responses[url], url)


class ConfigStub:
    def __init__(self, registry: dict) -> None:
        self.registry = registry

    def load_config(self, name: str) -> dict:
        if name != "updates":
            raise ValueError(name)
        return self.registry


class UpdateClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest_url = "https://example.com/captiona/latest.json"
        self.package_url = "https://example.com/captiona.avdapp"
        self.package = b"verified package bytes"
        self.manifest = {
            "formatVersion": 1,
            "appId": "captiona",
            "latestVersion": "1.0.0",
            "packageUrl": self.package_url,
            "sha256": hashlib.sha256(self.package).hexdigest(),
            "packageBytes": len(self.package),
            "releaseNotesUrl": "https://example.com/captiona/notes",
            "releasedAt": "2026-12-18T09:00:00Z",
        }
        self.registry = {
            "version": "1.0.0",
            "enabled": True,
            "defaults": {
                "timeoutSeconds": 30,
                "maxPackageBytes": 1024,
            },
            "apps": {
                "captiona": {
                    "enabled": True,
                    "provider": "https",
                    "manifestUrl": self.manifest_url,
                }
            },
        }

    def _client(self, responses: dict[str, bytes] | None = None):
        opener = OpenerStub(
            responses
            or {self.manifest_url: json.dumps(self.manifest).encode()}
        )
        client = UpdateClient(opener=opener)
        client._config_manager = ConfigStub(self.registry)
        return client, opener

    def test_disabled_updates_do_not_open_network(self) -> None:
        self.registry["enabled"] = False
        client, opener = self._client()

        self.assertIsNone(client.check_app("captiona"))
        self.assertEqual(opener.requests, [])

    def test_downloads_and_verifies_package(self) -> None:
        client, _ = self._client(
            {
                self.manifest_url: json.dumps(self.manifest).encode(),
                self.package_url: self.package,
            }
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch(
                "src.core.update_client.get_resolver"
            ) as resolver:
                resolver.return_value.ensure_path_exists.return_value = temp_dir
                downloaded = client.download_app("captiona")
                self.assertIsNotNone(downloaded)
                self.assertEqual(
                    downloaded.package_path.read_bytes(), self.package
                )

    def test_checksum_mismatch_removes_temporary_package(self) -> None:
        self.manifest["sha256"] = "0" * 64
        client, _ = self._client(
            {
                self.manifest_url: json.dumps(self.manifest).encode(),
                self.package_url: self.package,
            }
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch(
                "src.core.update_client.get_resolver"
            ) as resolver:
                resolver.return_value.ensure_path_exists.return_value = temp_dir
                with self.assertRaisesRegex(
                    UpdateClientError, "checksum"
                ):
                    client.download_app("captiona")
                self.assertFalse(
                    list((Path(temp_dir) / "updates").glob("*.avdapp"))
                )

    def test_non_https_manifest_url_is_rejected(self) -> None:
        self.registry["apps"]["captiona"]["manifestUrl"] = (
            "http://example.com/captiona/latest.json"
        )
        client, opener = self._client()

        with self.assertRaisesRegex(UpdateClientError, "HTTPS"):
            client.check_app("captiona")
        self.assertEqual(opener.requests, [])

    def test_check_available_apps_isolates_source_failures(self) -> None:
        client, _ = self._client()
        available = SimpleNamespace(latest_version="2.0.0")
        with patch.object(
            client,
            "check_app",
            side_effect=[
                available,
                UpdateClientError("server unavailable"),
                None,
            ],
        ):
            manifests, failures = client.check_available_apps(
                {
                    "captiona": "1.0.0",
                    "isola": "1.0.0",
                    "transcod": "1.0.0",
                }
            )

        self.assertEqual(manifests, {"captiona": available})
        self.assertEqual(
            failures,
            {"isola": "server unavailable"},
        )

    def test_check_available_apps_ignores_current_versions(self) -> None:
        client, _ = self._client()
        manifest = SimpleNamespace(latest_version="1.0.0")
        with patch.object(client, "check_app", return_value=manifest):
            manifests, failures = client.check_available_apps(
                {"captiona": "1.0.0"}
            )

        self.assertEqual(manifests, {})
        self.assertEqual(failures, {})


if __name__ == "__main__":
    unittest.main()
