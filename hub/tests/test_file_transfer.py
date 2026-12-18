import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.file_transfer import (
    TransferManifestError,
    TransferCoordinator,
    validate_transfer_manifest,
)


class TransferManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest = {
            "formatVersion": 1,
            "transferId": "transfer_001",
            "createdAt": "2026-12-18T15:00:00Z",
            "source": {
                "appId": "isola",
                "appVersion": "1.0.0",
                "jobId": "job-12",
            },
            "destinations": ["transcod", "captiona"],
            "action": "enqueue",
            "capabilities": ["audio", "stem"],
            "files": [
                {
                    "path": "outputs/vocals.wav",
                    "fileName": "vocals.wav",
                    "mediaType": "audio/wav",
                    "byteSize": 1234,
                    "sha256": "a" * 64,
                    "capabilities": ["audio", "stem"],
                }
            ],
            "retention": {
                "owner": "source-app",
                "deleteWhenConsumed": False,
            },
        }

    def test_valid_manifest_is_returned(self) -> None:
        transfer = validate_transfer_manifest(json.dumps(self.manifest))

        self.assertEqual(transfer.source_app, "isola")
        self.assertEqual(transfer.destinations, ("transcod", "captiona"))
        self.assertEqual(transfer.files[0]["fileName"], "vocals.wav")

    def test_unsafe_path_is_rejected(self) -> None:
        self.manifest["files"][0]["path"] = "../outside.wav"
        self.manifest["files"][0]["fileName"] = "outside.wav"

        with self.assertRaises(TransferManifestError):
            validate_transfer_manifest(self.manifest)

    def test_duplicate_file_path_is_rejected(self) -> None:
        self.manifest["files"].append(dict(self.manifest["files"][0]))

        with self.assertRaisesRegex(
            TransferManifestError, "duplicate files"
        ):
            validate_transfer_manifest(self.manifest)

    def test_invalid_action_is_rejected(self) -> None:
        self.manifest["action"] = "replace"

        with self.assertRaisesRegex(TransferManifestError, "action"):
            validate_transfer_manifest(self.manifest)

    def test_checksum_shape_is_rejected(self) -> None:
        self.manifest["files"][0]["sha256"] = "invalid"

        with self.assertRaisesRegex(TransferManifestError, "sha256"):
            validate_transfer_manifest(self.manifest)


class ResolverStub:
    def __init__(self, projects_path: Path) -> None:
        self.projects_path = projects_path

    def ensure_path_exists(self, key: str) -> str:
        if key != "projects":
            raise KeyError(key)
        self.projects_path.mkdir(parents=True, exist_ok=True)
        return str(self.projects_path)


class AppManagerStub:
    def __init__(self, apps: dict[str, SimpleNamespace]) -> None:
        self.apps = apps

    def get_app(self, app_id: str):
        return self.apps.get(app_id)


class TransferCoordinatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.content = b"verified source audio"
        self.manifest = {
            "formatVersion": 1,
            "transferId": "transfer-prepared-001",
            "createdAt": "2026-12-18T15:00:00Z",
            "source": {
                "appId": "isola",
                "appVersion": "1.0.0",
            },
            "destinations": ["transcod", "captiona"],
            "action": "enqueue",
            "files": [
                {
                    "path": "outputs/vocals.wav",
                    "fileName": "vocals.wav",
                    "mediaType": "audio/wav",
                    "byteSize": len(self.content),
                    "sha256": hashlib.sha256(self.content).hexdigest(),
                    "capabilities": ["audio", "stem"],
                }
            ],
            "retention": {
                "owner": "source-app",
                "deleteWhenConsumed": False,
            },
        }

    def test_prepares_verified_manifest_without_copying_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_root = root / "source"
            output = source_root / "outputs" / "vocals.wav"
            output.parent.mkdir(parents=True)
            output.write_bytes(self.content)
            projects = root / "projects"
            apps = {
                "transcod": SimpleNamespace(
                    installed=True, accepts_from=["audio", "video"]
                ),
                "captiona": SimpleNamespace(
                    installed=True, accepts_from=["audio"]
                ),
            }
            coordinator = TransferCoordinator(
                AppManagerStub(apps), ResolverStub(projects)
            )

            prepared = coordinator.prepare_transfer(
                self.manifest, source_root
            )
            staged = json.loads(
                (prepared.staging_path / "transfer_manifest.json").read_text(
                    encoding="utf-8"
                )
            )

            self.assertEqual(
                prepared.destination_files["captiona"],
                ("outputs/vocals.wav",),
            )
            self.assertFalse(
                (prepared.staging_path / "outputs" / "vocals.wav").exists()
            )
            self.assertEqual(
                staged["metadata"]["avdeck"]["resolvedFiles"][
                    "outputs/vocals.wav"
                ],
                str(output.resolve()),
            )

    def test_rejects_incompatible_destination(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_root = root / "source"
            output = source_root / "outputs" / "vocals.wav"
            output.parent.mkdir(parents=True)
            output.write_bytes(self.content)
            apps = {
                "transcod": SimpleNamespace(
                    installed=True, accepts_from=["video"]
                ),
                "captiona": SimpleNamespace(
                    installed=True, accepts_from=["audio"]
                ),
            }
            coordinator = TransferCoordinator(
                AppManagerStub(apps), ResolverStub(root / "projects")
            )

            with self.assertRaisesRegex(
                TransferManifestError, "cannot accept"
            ):
                coordinator.prepare_transfer(self.manifest, source_root)

    def test_rejects_changed_source_content(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source_root = root / "source"
            output = source_root / "outputs" / "vocals.wav"
            output.parent.mkdir(parents=True)
            output.write_bytes(b"changed content")
            self.manifest["files"][0]["byteSize"] = len(b"changed content")
            apps = {
                "transcod": SimpleNamespace(
                    installed=True, accepts_from=["audio"]
                ),
                "captiona": SimpleNamespace(
                    installed=True, accepts_from=["audio"]
                ),
            }
            coordinator = TransferCoordinator(
                AppManagerStub(apps), ResolverStub(root / "projects")
            )

            with self.assertRaisesRegex(
                TransferManifestError, "checksum mismatch"
            ):
                coordinator.prepare_transfer(self.manifest, source_root)

    def test_delivers_to_new_app_using_standard_transfer_argument(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            staging = Path(temp_dir)
            (staging / "transfer_manifest.json").write_text(
                json.dumps(self.manifest), encoding="utf-8"
            )
            transfer = validate_transfer_manifest(self.manifest)
            prepared = self._prepared(transfer, staging)
            manager = AppManagerStub(
                {
                    "transcod": SimpleNamespace(
                        installed=True,
                        accepts_from=["audio"],
                        handoff={"actions": ["enqueue"]},
                    )
                }
            )
            manager.is_app_running = lambda app_id: False
            manager.launch_app = Mock(return_value=True)
            coordinator = TransferCoordinator(manager)

            self.assertTrue(
                coordinator.deliver_transfer(prepared, "transcod")
            )
            args = manager.launch_app.call_args.args
            self.assertEqual(args[0], "transcod")
            self.assertEqual(args[1][0], "--avdeck-transfer")
            self.assertEqual(
                args[1][1],
                str(staging / "transfer_manifest.json"),
            )

    def test_delivers_to_running_app_through_declared_ipc(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            staging = Path(temp_dir)
            (staging / "transfer_manifest.json").write_text(
                json.dumps(self.manifest), encoding="utf-8"
            )
            transfer = validate_transfer_manifest(self.manifest)
            prepared = self._prepared(transfer, staging)
            manager = AppManagerStub(
                {
                    "transcod": SimpleNamespace(
                        installed=True,
                        accepts_from=["audio"],
                        handoff={
                            "actions": ["enqueue"],
                            "ipc": {
                                "transport": "localhost-tcp",
                                "host": "127.0.0.1",
                                "port": 43100,
                            },
                        },
                    )
                }
            )
            manager.is_app_running = lambda app_id: True
            sender = Mock(return_value=True)
            coordinator = TransferCoordinator(manager)

            self.assertTrue(
                coordinator.deliver_transfer(
                    prepared, "transcod", ipc_sender=sender
                )
            )
            payload = sender.call_args.args[1]
            self.assertEqual(payload["action"], "enqueue")
            self.assertEqual(payload["destinationApp"], "transcod")

    @staticmethod
    def _prepared(transfer, staging: Path):
        from src.core.file_transfer import PreparedTransfer

        return PreparedTransfer(
            manifest=transfer,
            staging_path=staging,
            destination_files={
                "transcod": ("outputs/vocals.wav",),
                "captiona": ("outputs/vocals.wav",),
            },
        )


if __name__ == "__main__":
    unittest.main()