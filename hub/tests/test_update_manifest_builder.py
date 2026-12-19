import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.app_packager import build_app_package
from src.core.update_manifest_builder import (
    UpdateManifestBuildError,
    build_update_manifest,
)
from src.core.update_manifest import validate_update_manifest


class UpdateManifestBuilderTests(unittest.TestCase):
    def test_builds_manifest_from_valid_package(self) -> None:
        demo_root = Path(__file__).resolve().parents[2] / "samples" / "avdeck-demo"
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            package = build_app_package(demo_root, root / "packages")
            output = root / "release" / "avdeck-demo-latest.json"
            released_at = datetime(
                2026, 12, 18, 20, 0, 0, tzinfo=timezone.utc
            )

            built = build_update_manifest(
                package.package_path,
                output,
                release_tag="avdeck-demo-1.0.0",
                minimum_hub_version="1.0.0",
                released_at=released_at,
            )

            payload = json.loads(output.read_text(encoding="utf-8"))
            validated = validate_update_manifest(
                payload, expected_app_id="avdeck-demo"
            )
            self.assertEqual(built.path, output)
            self.assertEqual(validated.latest_version, "1.0.0")
            self.assertEqual(
                payload["packageBytes"], package.package_path.stat().st_size
            )
            self.assertEqual(payload["releasedAt"], "2026-12-18T20:00:00Z")
            self.assertIn(
                "/NineO1/AVDeck/releases/download/avdeck-demo-1.0.0/",
                payload["packageUrl"],
            )

    def test_rejects_invalid_repository(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            package = build_app_package(
                Path(__file__).resolve().parents[2]
                / "samples"
                / "avdeck-demo",
                root / "packages",
            )

            with self.assertRaisesRegex(
                UpdateManifestBuildError, "Invalid GitHub repository"
            ):
                build_update_manifest(
                    package.package_path,
                    root / "latest.json",
                    repository="not a repository",
                )


if __name__ == "__main__":
    unittest.main()
