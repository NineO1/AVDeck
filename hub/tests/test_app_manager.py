import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from unittest.mock import Mock


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.app_manager import (
    AppManager,
    AppUninstallError,
    AppUpdateError,
)
from src.core.app_package import AppPackageError
from src.core.app_registry import AppRegistry
from src.core.windows_shortcuts import ShortcutRecord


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
    def __init__(
        self,
        apps_path: Path,
        install_paths: dict[str, str] | None = None,
    ) -> None:
        self.apps_path = apps_path
        self.install_paths = install_paths or {}

    def load_config(self, config_name: str) -> dict:
        if config_name == "hub":
            return {
                "apps": {
                    "installPaths": self.install_paths,
                },
                "performance": {
                    "maxConcurrentApps": 5,
                },
            }
        app_id = config_name.split(":", 1)[1]
        with (self.apps_path / app_id / "config.json").open(
            encoding="utf-8-sig"
        ) as config_file:
            return json.load(config_file)

    @staticmethod
    def validate_config(config: dict, config_name: str) -> bool:
        return (
            config_name == "app"
            and bool(config.get("appId"))
            and bool(config.get("version"))
        )

    @staticmethod
    def clear_cache(config_name: str) -> None:
        return None


class AppManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        AppManager._instance = None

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
                "handoff": {
                    "actions": ["open", "enqueue"],
                },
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

    def test_reconciles_process_exit_status(self) -> None:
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

            app = Mock(
                appId="sample-app",
                status=Mock(),
                process_id=123,
            )
            manager._registry.add_app(app)
            process = Mock()
            process.poll.return_value = 0
            manager._running_processes["sample-app"] = process

            self.assertFalse(manager.is_app_running("sample-app"))
            self.assertEqual(app.process_id, -1)
            self.assertEqual(app.status.value, "idle")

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

    def test_installs_to_configured_app_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apps_path = root / "apps"
            apps_path.mkdir()
            custom_path = root / "custom" / "Sample App"
            package_path = self._create_package(root)
            config_manager = ConfigManagerStub(
                apps_path,
                {"sample-app": str(custom_path)},
            )

            with (
                patch(
                    "src.core.app_manager.get_resolver",
                    return_value=ResolverStub(apps_path),
                ),
                patch(
                    "src.core.app_manager.get_config_manager",
                    return_value=config_manager,
                ),
            ):
                manager = AppManager()
                app = manager.install_app(package_path)

            self.assertTrue((custom_path / "config.json").is_file())
            self.assertEqual(
                (
                    Path(apps_path.parent) / app.app_root
                ).resolve(),
                custom_path.resolve(),
            )

    def test_launch_is_blocked_at_max_concurrent_apps(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            apps_path = Path(temp_dir) / "apps"
            apps_path.mkdir()
            config_manager = ConfigManagerStub(apps_path)
            config_manager.max_concurrent = 1

            def load_config(config_name: str) -> dict:
                if config_name == "hub":
                    return {
                        "apps": {"installPaths": {}},
                        "performance": {
                            "maxConcurrentApps": (
                                config_manager.max_concurrent
                            )
                        },
                    }
                return ConfigManagerStub.load_config(
                    config_manager, config_name
                )

            config_manager.load_config = load_config
            with (
                patch(
                    "src.core.app_manager.get_resolver",
                    return_value=ResolverStub(apps_path),
                ),
                patch(
                    "src.core.app_manager.get_config_manager",
                    return_value=config_manager,
                ),
            ):
                manager = AppManager()
                manager._running_processes["first"] = Mock(
                    poll=Mock(return_value=None)
                )
                target = Mock()
                target.name = "Second"
                target.appId = "second"
                target.entry_point = "src/main.py"
                target.app_root = "second"
                manager._registry.add_app(target)

                self.assertFalse(manager.launch_app("second"))

            self.assertIn(
                "configured limit is 1",
                manager.last_launch_error or "",
            )
            self.assertNotIn(
                "second", manager._running_processes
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
                process = Mock()
                process.poll.return_value = None
                manager._running_processes["sample-app"] = process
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

    def test_update_replaces_app_and_preserves_compatible_settings(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apps_path = root / "apps"
            apps_path.mkdir()
            old_package = self._create_package(root, version="1.0.0")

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
                manager.install_app(old_package)
                old_config_path = apps_path / "sample-app" / "config.json"
                old_config = json.loads(old_config_path.read_text())
                old_config["settings"] = {
                    "theme": "custom",
                    "workers": 7,
                    "obsolete": "remove-me",
                }
                old_config_path.write_text(json.dumps(old_config))

                new_package = self._create_package(
                    root,
                    version="2.0.0",
                    settings={
                        "theme": "default",
                        "workers": 4,
                        "newOption": True,
                    },
                )
                updated = manager.update_app("sample-app", new_package)
                updated_config = json.loads(old_config_path.read_text())

            self.assertEqual(updated.version, "2.0.0")
            self.assertEqual(
                updated_config["settings"],
                {
                    "theme": "custom",
                    "workers": 7,
                    "newOption": True,
                },
            )
            self.assertFalse(
                list(apps_path.glob(".sample-app-backup-*"))
            )

    def test_update_restores_previous_version_after_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apps_path = root / "apps"
            apps_path.mkdir()
            old_package = self._create_package(root, version="1.0.0")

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
                manager.install_app(old_package)
                new_package = self._create_package(
                    root, version="2.0.0"
                )
                with (
                    patch.object(
                        manager,
                        "install_app",
                        side_effect=AppPackageError("simulated failure"),
                    ),
                    self.assertRaisesRegex(
                        AppPackageError, "simulated failure"
                    ),
                ):
                    manager.update_app("sample-app", new_package)

            self.assertTrue((apps_path / "sample-app").is_dir())
            restored = json.loads(
                (apps_path / "sample-app" / "config.json").read_text()
            )
            self.assertEqual(restored["version"], "1.0.0")
            self.assertEqual(manager.get_app("sample-app").version, "1.0.0")
            self.assertFalse(
                list(apps_path.glob(".sample-app-backup-*"))
            )

    def test_update_rejects_same_version(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apps_path = root / "apps"
            apps_path.mkdir()
            package = self._create_package(root, version="1.0.0")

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
                manager.install_app(package)
                with self.assertRaisesRegex(
                    AppUpdateError, "not newer"
                ):
                    manager.update_app("sample-app", package)

    def test_install_and_uninstall_manage_start_menu_shortcut(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            apps_path = root / "apps"
            apps_path.mkdir()
            shortcut = {
                "displayName": "Sample App",
                "startMenuFolder": "AVDeck",
                "iconPath": "assets/sample.ico",
                "arguments": [],
                "workingDirectory": ".",
            }
            package_path = self._create_package(
                root, shortcut=shortcut
            )
            shortcut_manager = Mock()
            shortcut_manager.create.return_value = ShortcutRecord(
                "AVDeck/Sample App.lnk"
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
                patch(
                    "src.core.app_manager.WindowsShortcutManager",
                    return_value=shortcut_manager,
                ),
            ):
                manager = AppManager()
                manager.install_app(package_path)
                metadata = json.loads(
                    (
                        apps_path
                        / "sample-app"
                        / ".avdeck-install.json"
                    ).read_text(encoding="utf-8")
                )
                manager.uninstall_app("sample-app")

            self.assertEqual(
                metadata["shortcut"]["relativePath"],
                "AVDeck/Sample App.lnk",
            )
            shortcut_manager.create.assert_called_once()
            shortcut_manager.remove.assert_called_once_with(
                metadata["shortcut"]
            )

    @staticmethod
    def _create_package(
        root: Path,
        version: str = "1.0.0",
        settings: dict | None = None,
        shortcut: dict | None = None,
    ) -> Path:
        payload = {
            "src/main.py": b"print('sample')\n",
            "config.json": json.dumps(
                {
                    "appId": "sample-app",
                    "version": version,
                    "name": "Sample App",
                    "description": "Test package",
                    "installed": False,
                    "settings": settings or {},
                    **({"shortcut": shortcut} if shortcut else {}),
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
            "version": version,
            "entryPoint": "src/main.py",
            "configFile": "config.json",
            "files": [
                {
                    "path": path,
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
                for path, content in payload.items()
            ],
            **({"shortcut": shortcut} if shortcut else {}),
        }
        if shortcut:
            icon_path = "assets/sample.ico"
            icon_content = b"icon"
            payload[icon_path] = icon_content
            manifest["files"].append(
                {
                    "path": icon_path,
                    "sha256": hashlib.sha256(icon_content).hexdigest(),
                }
            )
        package_path = root / "sample.avdapp"
        with zipfile.ZipFile(package_path, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            for path, content in payload.items():
                archive.writestr(path, content)
        return package_path


if __name__ == "__main__":
    unittest.main()