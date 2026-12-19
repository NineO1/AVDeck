import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
HUB_ROOT = REPOSITORY_ROOT / "hub"
sys.path.insert(0, str(HUB_ROOT))

from src.core.app_manager import AppManager
from src.core.app_packager import build_app_package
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
    def __init__(self, apps_path: Path) -> None:
        self.apps_path = apps_path

    def load_config(self, config_name: str) -> dict:
        if config_name == "hub":
            return {
                "apps": {"installPaths": {}},
                "performance": {"maxConcurrentApps": 5},
            }
        app_id = config_name.split(":", 1)[1]
        return json.loads(
            (self.apps_path / app_id / "config.json").read_text(
                encoding="utf-8-sig"
            )
        )

    @staticmethod
    def validate_config(config: dict, config_name: str) -> bool:
        return config_name == "app" and bool(config.get("appId"))

    @staticmethod
    def clear_cache(config_name: str) -> None:
        return None


class DemoAppLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        AppManager._instance = None

    def tearDown(self) -> None:
        AppManager._instance = None

    def test_demo_package_completes_install_launch_update_uninstall(
        self,
    ) -> None:
        source = REPOSITORY_ROOT / "samples" / "avdeck-demo"
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            packages = root / "packages"
            version_one = build_app_package(source, packages)

            version_two_source = root / "avdeck-demo"
            shutil.copytree(source, version_two_source)
            config_path = version_two_source / "config.json"
            config = json.loads(config_path.read_text(encoding="utf-8-sig"))
            config["version"] = "1.1.0"
            config["settings"]["general"]["release"] = "update-test"
            config_path.write_text(
                json.dumps(config, indent=2) + "\n", encoding="utf-8"
            )
            main_path = version_two_source / "src" / "main.py"
            main_path.write_text(
                main_path.read_text(encoding="utf-8").replace(
                    'VERSION = "1.0.0"', 'VERSION = "1.1.0"'
                ),
                encoding="utf-8",
            )
            version_two = build_app_package(version_two_source, packages)

            apps_path = root / "runtime" / "apps"
            resolver = ResolverStub(apps_path)
            manager = AppManager()
            manager._resolver = resolver
            manager._config_manager = ConfigManagerStub(apps_path)
            manager._shortcut_manager = Mock()
            manager._shortcut_manager.create.side_effect = (
                lambda app, app_root: ShortcutRecord(
                    f"AVDeck/{app.name}.lnk"
                )
            )
            manager._discover_apps()

            installed = manager.install_app(version_one.package_path)
            self.assertEqual(installed.version, "1.0.0")
            manager._shortcut_manager.create.assert_called()

            self.assertTrue(
                manager.launch_app(
                    "avdeck-demo", arguments=["--avdeck-smoke-test"]
                )
            )
            process = manager._running_processes["avdeck-demo"]
            stdout, stderr = process.communicate(timeout=15)
            self.assertEqual(process.returncode, 0, stderr.decode())
            smoke = json.loads(stdout.decode())
            self.assertEqual(smoke["appId"], "avdeck-demo")
            self.assertEqual(smoke["version"], "1.0.0")

            manager.refresh_process_states()
            updated = manager.update_app(
                "avdeck-demo", version_two.package_path
            )
            self.assertEqual(updated.version, "1.1.0")
            manager._shortcut_manager.create.assert_called()

            installed_config = json.loads(
                (apps_path / "avdeck-demo" / "config.json").read_text(
                    encoding="utf-8-sig"
                )
            )
            self.assertEqual(
                installed_config["settings"]["general"]["welcomeMessage"],
                "AVDeck demo is ready.",
            )

            self.assertTrue(manager.uninstall_app("avdeck-demo"))
            self.assertFalse((apps_path / "avdeck-demo").exists())
            manager._shortcut_manager.remove.assert_called_once()


if __name__ == "__main__":
    unittest.main()
