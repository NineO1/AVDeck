import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.app_manager import AppManager, AppUninstallError
from src.core.app_package import AppPackageError
from src.core.app_registry import AppRegistry


class ResolverStub:
    def __init__(self, apps_path: Path) -> None:
        self.apps_path = apps_path

    def get_path(self, key: str) -> str:
        if key != "apps":
            raise KeyError(key)
        return str(self.apps_path)

    def get_base_path(self) -> str:
        return str(self.apps_path.parent)


class ConfigManagerStub:
    def __init__(self, apps_path: Path) -> None:
        self.apps_path = apps_path

    def load_config(self, config_name: str) -> dict:
        app_id = config_name.split(":", 1)[1]
        with (self.apps_path / app_id / "config.json").open(
            encoding="utf-8-sig"
        ) as config_file:
            return json.load(config_file)

    @staticmethod
    def validate_config(config: dict, config_name: str) -> bool:
        return (
            config_name == "app"
            and config.get("appId") == "sample-app"
            and config.get("version") == "1.0.0"
        )

    @staticmethod
    def clear_cache(config_name: str) -> None:
        return None


class AppManagerTests(unittest.TestCase):
    def tearDown(self) -> None:
        AppManager._instance = None

    def test_discovers_configured_app(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            apps_path = Path(temp_dir) / "apps"
            app_path = apps_path / "sample"
            app_path.mkdir(parents=True)
            config = {
                "appId": "sample",
                "version": "1.2.3",
                "name": "Sample",
                "description": "Test app",
                "installed": True,
                "settings": {},
                "paths": {
                    "appRoot": "sample",
                    "configFile": "apps/sample/config.json",
                    "dataDir": "shared/data/projects/sample",
                },
                "capabilities": {
                    "acceptsFrom": ["audio"],
                    "outputTypes": ["srt"],
                },
            }
            (app_path / "config.json").write_text(
                json.dumps(config), encoding="utf-8"
            )

            with (
                patch(
                    "src.core.app_manager.get_resolver",
                    return_value=ResolverStub(apps_path),
                ),
                patch(
                    "src.core.app_manager.get_config_manager",
                    return_value=ConfigManagerStub(apps_path),
                ),
            ):
                manager = AppManager()

        apps = manager.get_installed_apps()
        self.assertEqual([app.name for app in apps], ["Sample"])
        self.assertEqual(apps[0].accepts_from, ["audio"])
        self.assertIsInstance(manager.get_app_registry(), AppRegistry)

    def test_empty_apps_directory_is_supported(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            apps_path = Path(temp_dir) / "apps"
            apps_path.mkdir()

            with (
                patch(
                    "src.core.app_manager.get_resolver",
                    return_value=ResolverStub(apps_path),
                ),
                patch(
                    "src.core.app_manager.get_config_manager",
                    return_value=ConfigManagerStub(apps_path),
                ),
            ):
                manager = AppManager()

        self.assertEqual(manager.get_installed_apps(), [])
        self.assertFalse(manager.is_app_running("missing"))

    def test_installs_valid_package_transactionally(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apps_path = root / "apps"
            apps_path.mkdir()
            package_path = self._create_package(root)

            with (
                patch(
                    "src.core.app_manager.get_resolver",
                    return_value=ResolverStub(apps_path),
                ),
                patch(
                    "src.core.app_manager.get_config_manager",
                    return_value=ConfigManagerStub(apps_path),
                ),
            ):
                manager = AppManager()
                app = manager.install_app(package_path)

            installed_config = json.loads(
                (apps_path / "sample-app" / "config.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(app.name, "Sample App")
            self.assertTrue(installed_config["installed"])
            self.assertTrue(
                (apps_path / "sample-app" / ".avdeck-install.json").is_file()
            )
            self.assertFalse(
                list(apps_path.glob(".sample-app-staging-*"))
            )

    def test_refuses_to_replace_existing_app(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apps_path = root / "apps"
            (apps_path / "sample-app").mkdir(parents=True)
            package_path = self._create_package(root)

            with (
                patch(
                    "src.core.app_manager.get_resolver",
                    return_value=ResolverStub(apps_path),
                ),
                patch(
                    "src.core.app_manager.get_config_manager",
                    return_value=ConfigManagerStub(apps_path),
                ),
            ):
                manager = AppManager()
                with self.assertRaisesRegex(
                    AppPackageError, "already installed"
                ):
                    manager.install_app(package_path)

    def test_install_rolls_back_staging_on_extraction_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apps_path = root / "apps"
            apps_path.mkdir()
            package_path = self._create_package(root)

            with (
                patch(
                    "src.core.app_manager.get_resolver",
                    return_value=ResolverStub(apps_path),
                ),
                patch(
                    "src.core.app_manager.get_config_manager",
                    return_value=ConfigManagerStub(apps_path),
                ),
                patch(
                    "src.core.app_manager.extract_validated_app_package",
                    side_effect=OSError("simulated extraction failure"),
                ),
            ):
                manager = AppManager()
                with self.assertRaisesRegex(
                    OSError, "simulated extraction failure"
                ):
                    manager.install_app(package_path)

            self.assertFalse((apps_path / "sample-app").exists())
            self.assertFalse(
                list(apps_path.glob(".sample-app-staging-*"))
            )

    def test_uninstall_removes_managed_app_but_preserves_shared_data(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apps_path = root / "apps"
            apps_path.mkdir()
            package_path = self._create_package(root)
            project_file = (
                root / "shared" / "data" / "projects" / "sample-app" / "job.txt"
            )
            project_file.parent.mkdir(parents=True)
            project_file.write_text("keep me", encoding="utf-8")

            with (
                patch(
                    "src.core.app_manager.get_resolver",
                    return_value=ResolverStub(apps_path),
                ),
                patch(
                    "src.core.app_manager.get_config_manager",
                    return_value=ConfigManagerStub(apps_path),
                ),
            ):
                manager = AppManager()
                manager.install_app(package_path)
                self.assertTrue(manager.uninstall_app("sample-app"))

            self.assertFalse((apps_path / "sample-app").exists())
            self.assertEqual(project_file.read_text(encoding="utf-8"), "keep me")
            self.assertIsNone(manager.get_app("sample-app"))

    def test_uninstall_refuses_running_app(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apps_path = root / "apps"
            apps_path.mkdir()
            package_path = self._create_package(root)

            with (
                patch(
                    "src.core.app_manager.get_resolver",
                    return_value=ResolverStub(apps_path),
                ),
                patch(
                    "src.core.app_manager.get_config_manager",
                    return_value=ConfigManagerStub(apps_path),
                ),
            ):
                manager = AppManager()
                manager.install_app(package_path)
                manager._running_processes["sample-app"] = object()
                with self.assertRaisesRegex(
                    AppUninstallError, "Close sample-app"
                ):
                    manager.uninstall_app("sample-app")

            self.assertTrue((apps_path / "sample-app").is_dir())

    def test_uninstall_refuses_unmanaged_app(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apps_path = root / "apps"
            app_path = apps_path / "sample-app"
            app_path.mkdir(parents=True)
            (app_path / "config.json").write_text(
                json.dumps(
                    {
                        "appId": "sample-app",
                        "version": "1.0.0",
                        "name": "Sample App",
                        "installed": True,
                        "settings": {},
                        "paths": {
                            "appRoot": "sample-app",
                            "configFile": "apps/sample-app/config.json",
                            "dataDir": "data",
                        },
                        "capabilities": {},
                    }
                ),
                encoding="utf-8",
            )

            with (
                patch(
                    "src.core.app_manager.get_resolver",
                    return_value=ResolverStub(apps_path),
                ),
                patch(
                    "src.core.app_manager.get_config_manager",
                    return_value=ConfigManagerStub(apps_path),
                ),
            ):
                manager = AppManager()
                with self.assertRaisesRegex(
                    AppUninstallError, "AVDeck-managed install"
                ):
                    manager.uninstall_app("sample-app")

            self.assertTrue(app_path.is_dir())

    @staticmethod
    def _create_package(root: Path) -> Path:
        payload = {
            "src/main.py": b"print('sample')\n",
            "config.json": json.dumps(
                {
                    "appId": "sample-app",
                    "version": "1.0.0",
                    "name": "Sample App",
                    "description": "Test package",
                    "installed": False,
                    "settings": {},
                    "paths": {
                        "appRoot": "sample-app",
                        "configFile": "config.json",
                        "dataDir": "data",
                    },
                    "capabilities": {
                        "acceptsFrom": [],
                        "outputTypes": [],
                    },
                }
            ).encode(),
        }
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
        package_path = root / "sample.avdapp"
        with zipfile.ZipFile(package_path, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            for path, content in payload.items():
                archive.writestr(path, content)
        return package_path


if __name__ == "__main__":
    unittest.main()