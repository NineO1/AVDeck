import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.app_packager import build_app_package


class AppPackagerTests(unittest.TestCase):
    def _app_folder(self, root: Path) -> Path:
        app_root = root / "sample-app"
        (app_root / "src").mkdir(parents=True)
        (app_root / "assets").mkdir()
        (app_root / ".venv" / "cache").mkdir(parents=True)
        (app_root / "src" / "main.py").write_text(
            "print('sample')\n", encoding="utf-8"
        )
        (app_root / "assets" / "sample.ico").write_bytes(b"icon")
        (app_root / "LICENSE").write_text("license", encoding="utf-8")
        (app_root / ".env").write_text("TOKEN=secret", encoding="utf-8")
        (app_root / ".venv" / "cache" / "data.bin").write_bytes(
            b"excluded"
        )
        (app_root / "config.json").write_text(
            json.dumps(
                {
                    "appId": "sample-app",
                    "version": "1.2.0",
                    "name": "Sample App",
                    "description": "Package test",
                    "installed": True,
                    "entryPoint": "src/main.py",
                    "shortcut": {
                        "displayName": "Sample App",
                        "startMenuFolder": "AVDeck",
                        "iconPath": "assets/sample.ico",
                        "arguments": [],
                        "workingDirectory": ".",
                    },
                    "settings": {},
                    "paths": {
                        "appRoot": "sample-app",
                        "configFile": "config.json",
                        "dataDir": "data",
                    },
                    "capabilities": {
                        "acceptsFrom": ["audio"],
                        "outputTypes": ["audio"],
                    },
                }
            ),
            encoding="utf-8",
        )
        return app_root

    def test_builds_valid_package_and_excludes_sensitive_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            app_root = self._app_folder(root)
            output = root / "packages"

            built = build_app_package(app_root, output)

            self.assertTrue(built.package_path.is_file())
            self.assertEqual(
                built.validation.manifest["appId"], "sample-app"
            )
            with zipfile.ZipFile(built.package_path) as archive:
                names = set(archive.namelist())
                self.assertNotIn(".env", names)
                self.assertFalse(
                    any(".venv" in name for name in names)
                )
                packaged_config = json.loads(
                    archive.read("config.json").decode("utf-8")
                )
                self.assertFalse(packaged_config["installed"])
                self.assertIn("assets/sample.ico", names)
                self.assertIn("LICENSE", names)

    def test_command_line_builder_creates_package(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            app_root = self._app_folder(root)
            output = root / "packages"

            result = subprocess.run(
                [
                    sys.executable,
                    str(HUB_ROOT / "tools" / "build_app_package.py"),
                    str(app_root),
                    "--output",
                    str(output),
                ],
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(
                (output / "sample-app-1.2.0.avdapp").is_file()
            )


if __name__ == "__main__":
    unittest.main()
