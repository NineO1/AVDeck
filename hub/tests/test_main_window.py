import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from PyQt6.QtWidgets import QApplication, QLabel, QMessageBox

from src.core.app_manager import get_app_manager
from src.core.config_manager import get_config_manager
from src.main import RuntimeServices
from src.ui.main_window import MainWindow


class MainWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        config_manager = get_config_manager()
        runtime = RuntimeServices(
            app_manager=get_app_manager(),
            hub_config=config_manager.load_config("hub"),
            theme_config=config_manager.load_config("theme"),
        )
        self.window = MainWindow(runtime)

    def tearDown(self) -> None:
        self.window.close()
        self.application.processEvents()

    def test_uses_configured_title_and_dimensions(self) -> None:
        self.assertEqual(self.window.windowTitle(), "AVDeck")
        self.assertEqual(self.window.width(), 1200)
        self.assertEqual(self.window.height(), 800)
        self.assertFalse(self.window.windowIcon().isNull())

    def test_empty_state_and_placeholder_menus_are_present(self) -> None:
        labels = self.window.findChildren(QLabel)
        empty_state = [
            label for label in labels if label.objectName() == "EmptyState"
        ]

        self.assertTrue(empty_state)
        self.assertEqual(len(self.window.menuBar().actions()), 3)
        for menu_action in self.window.menuBar().actions():
            self.assertTrue(menu_action.menu().actions())

        self.assertTrue(
            self.window.menuBar().actions()[0].menu().actions()[0].isEnabled()
        )
        self.assertTrue(
            self.window.menuBar().actions()[1].menu().actions()[0].isEnabled()
        )
        self.assertFalse(
            self.window.menuBar().actions()[2].menu().actions()[0].isEnabled()
        )

    @patch("src.ui.main_window.QMessageBox.information")
    def test_install_package_calls_manager_and_refreshes(
        self, information: Mock
    ) -> None:
        installed_app = Mock(name="InstalledApp")
        installed_app.name = "Sample"
        installed_app.version = "1.0.0"

        with (
            patch.object(
                self.window.runtime.app_manager,
                "install_app",
                return_value=installed_app,
            ) as install,
            patch.object(self.window, "refresh_apps") as refresh,
        ):
            result = self.window.install_package("sample.avdapp")

        self.assertTrue(result)
        install.assert_called_once_with("sample.avdapp")
        refresh.assert_called_once()
        information.assert_called_once()

    @patch("src.ui.main_window.QMessageBox.information")
    @patch(
        "src.ui.main_window.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Yes,
    )
    def test_request_update_downloads_applies_and_cleans_package(
        self, question: Mock, information: Mock
    ) -> None:
        app = SimpleNamespace(
            appId="captiona", name="Captiona", version="1.0.0"
        )
        manifest = SimpleNamespace(
            latest_version="2.0.0",
            minimum_hub_version=None,
            release_notes_url="https://example.com/notes",
        )
        with tempfile.NamedTemporaryFile(suffix=".avdapp", delete=False) as file:
            package_path = Path(file.name)
        downloaded = SimpleNamespace(
            manifest=manifest, package_path=package_path
        )
        updated = SimpleNamespace(name="Captiona", version="2.0.0")

        with (
            patch.object(
                self.window.runtime.app_manager,
                "get_app",
                return_value=app,
            ),
            patch.object(
                self.window.runtime.app_manager,
                "update_app",
                return_value=updated,
            ) as update,
            patch.object(
                self.window.update_client,
                "check_app",
                return_value=manifest,
            ),
            patch.object(
                self.window.update_client,
                "download_app",
                return_value=downloaded,
            ),
            patch.object(self.window, "refresh_apps") as refresh,
        ):
            result = self.window.request_update("captiona")

        self.assertTrue(result)
        update.assert_called_once_with("captiona", package_path)
        refresh.assert_called_once()
        question.assert_called_once()
        information.assert_called_once()
        self.assertFalse(package_path.exists())

    def test_request_launch_updates_running_controls(self) -> None:
        app = SimpleNamespace(
            appId="captiona", name="Captiona", version="1.0.0"
        )

        with (
            patch.object(
                self.window.runtime.app_manager,
                "get_app",
                return_value=app,
            ),
            patch.object(
                self.window.runtime.app_manager,
                "is_app_running",
                return_value=False,
            ),
            patch.object(
                self.window.runtime.app_manager,
                "launch_app",
                return_value=True,
            ) as launch,
            patch.object(
                self.window, "_sync_app_card_controls"
            ) as sync,
        ):
            result = self.window.request_launch("captiona")

        self.assertTrue(result)
        launch.assert_called_once_with("captiona")
        sync.assert_called_once_with("captiona")

    @patch("src.ui.components.settings_panel.SettingsPanel.exec")
    def test_settings_action_opens_hub_settings(self, execute: Mock) -> None:
        self.window.open_settings()
        execute.assert_called_once()


if __name__ == "__main__":
    unittest.main()
