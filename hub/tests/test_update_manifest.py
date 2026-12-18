import json
import sys
import unittest
from pathlib import Path


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.update_manifest import (
    UpdateManifestError,
    validate_update_manifest,
)


class UpdateManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest = {
            "formatVersion": 1,
            "appId": "captiona",
            "latestVersion": "1.2.0",
            "minimumHubVersion": "0.2.0",
            "packageUrl": (
                "https://github.com/NineO1/AVDeck-Releases/releases/"
                "download/captiona-1.2.0/captiona.avdapp"
            ),
            "sha256": "a" * 64,
            "packageBytes": 123456,
            "releaseNotesUrl": (
                "https://github.com/NineO1/AVDeck-Releases/releases/"
                "tag/captiona-1.2.0"
            ),
            "releasedAt": "2026-12-18T09:00:00Z",
        }

    def test_valid_json_manifest_is_returned(self) -> None:
        update = validate_update_manifest(
            json.dumps(self.manifest), expected_app_id="captiona"
        )

        self.assertEqual(update.latest_version, "1.2.0")
        self.assertEqual(update.package_bytes, 123456)

    def test_wrong_app_id_is_rejected(self) -> None:
        with self.assertRaisesRegex(UpdateManifestError, "expected 'isola'"):
            validate_update_manifest(
                self.manifest, expected_app_id="isola"
            )

    def test_non_https_package_url_is_rejected(self) -> None:
        self.manifest["packageUrl"] = (
            "http://example.com/captiona.avdapp"
        )

        with self.assertRaisesRegex(UpdateManifestError, "packageUrl"):
            validate_update_manifest(self.manifest)

    def test_non_package_url_is_rejected(self) -> None:
        self.manifest["packageUrl"] = (
            "https://example.com/captiona.zip"
        )

        with self.assertRaisesRegex(UpdateManifestError, "packageUrl"):
            validate_update_manifest(self.manifest)

    def test_invalid_checksum_is_rejected(self) -> None:
        self.manifest["sha256"] = "not-a-checksum"

        with self.assertRaisesRegex(UpdateManifestError, "sha256"):
            validate_update_manifest(self.manifest)


if __name__ == "__main__":
    unittest.main()
