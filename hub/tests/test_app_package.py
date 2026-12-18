import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.app_package import AppPackageError, validate_app_package


class AppPackageTests(unittest.TestCase):
    def _create_package(
        self,
        directory: Path,
        *,
        extra_files: dict[str, bytes] | None = None,
        manifest_override: dict | None = None,
        create_bad_checksum: bool = False,
    ) -> Path:
        package_path = directory / "sample.avdapp"
        payload = {
            "src/main.py": b"print('sample')\n",
            "config.json": b'{"installed": false}\n',
        }
        payload.update(extra_files or {})
        manifest = {
            "formatVersion": 1,
            "appId": "sample-app",
            "name": "Sample App",
            "version": "1.0.0",
            "entryPoint": "src/main.py",
            "configFile": "config.json",
            "files": [
                {
                    "path": path,
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
                for path, content in payload.items()
            ],
        }
        if manifest_override:
            manifest.update(manifest_override)
        if create_bad_checksum:
            manifest["files"][0]["sha256"] = "0" * 64

        with zipfile.ZipFile(package_path, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            for path, content in payload.items():
                archive.writestr(path, content)

        return package_path

    def test_valid_package_is_returned_without_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            package = self._create_package(Path(temp_dir))
            validated = validate_app_package(package)

        self.assertEqual(validated.manifest["appId"], "sample-app")
        self.assertIn("src/main.py", validated.package_files)

    def test_checksum_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            package = self._create_package(
                Path(temp_dir), create_bad_checksum=True
            )
            with self.assertRaisesRegex(AppPackageError, "Checksum mismatch"):
                validate_app_package(package)

    def test_unsafe_path_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            package = self._create_package(
                Path(temp_dir), extra_files={"../escape.txt": b"no"}
            )
            with self.assertRaisesRegex(AppPackageError, "Unsafe package path"):
                validate_app_package(package)

    def test_missing_entry_point_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            package = self._create_package(
                Path(temp_dir),
                manifest_override={"entryPoint": "src/missing.py"},
            )
            with self.assertRaisesRegex(
                AppPackageError, "entryPoint is not a package file"
            ):
                validate_app_package(package)

    def test_undeclared_file_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            package = self._create_package(Path(temp_dir))
            with zipfile.ZipFile(package, "a") as archive:
                archive.writestr("unlisted.txt", b"hidden")

            with self.assertRaisesRegex(AppPackageError, "undeclared files"):
                validate_app_package(package)

    def test_shortcut_icon_must_be_a_package_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            package = self._create_package(
                Path(temp_dir),
                manifest_override={
                    "shortcut": {
                        "displayName": "Sample App",
                        "startMenuFolder": "AVDeck",
                        "iconPath": "assets/sample.ico",
                    }
                },
            )

            with self.assertRaisesRegex(
                AppPackageError, "shortcut icon"
            ):
                validate_app_package(package)


if __name__ == "__main__":
    unittest.main()
