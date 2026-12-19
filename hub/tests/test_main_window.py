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

from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QMessageBox,
    QPushButton,
)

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
        self.assertEqual(self.window.width(), 1060)
        self.assertEqual(self.window.height(), 660)
        self.assertEqual(self.window.minimumWidth(), 900)
        self.assertEqual(self.window.minimumHeight(), 600)
        self.assertFalse(self.window.windowIcon().isNull())

    def test_reference_shell_and_five_app_catalog_are_present(self) -> None:
        cards = [
            widget
            for widget in self.window.findChildren(QFrame)
            if widget.objectName() == "AppCard"
        ]

        self.assertEqual(len(cards), 5)
        self.assertEqual(self.window.sidebar.width(), 200)
        self.assertEqual(self.window.title_bar.height(), 48)
        self.assertEqual(self.window.search_input.width(), 320)
        self.assertTrue(self.window.apps_nav.isChecked())
        self.assertEqual(
            self.window.page_title.text(),
            "All Apps",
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
            appId="captiona",
            name="Captiona",
            version="1.0.0",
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
        self.assertGreaterEqual(refresh.call_count, 2)
        question.assert_called_once()
        information.assert_called_once()
        self.assertFalse(package_path.exists())

    def test_request_launch_updates_running_controls(self) -> None:
        app = SimpleNamespace(
            appId="captiona",
            name="Captiona",
            version="1.0.0",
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

    @patch("src.ui.main_window.QMessageBox.warning")
    def test_launch_limit_message_is_shown(
        self, warning: Mock
    ) -> None:
        app = SimpleNamespace(
            appId="captiona", name="Captiona", version="1.0.0"
        )
        self.window.runtime.app_manager.last_launch_error = (
            "The configured limit is 2."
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
                return_value=False,
            ),
        ):
            self.assertFalse(self.window.request_launch("captiona"))

        self.assertIn(
            "configured limit",
            warning.call_args.args[2],
        )

    def test_settings_action_opens_hub_settings(self) -> None:
        self.window.open_settings()
        self.assertIs(
            self.window.pages.currentWidget(),
            self.window.settings_page,
        )
        self.assertTrue(self.window.settings_nav.isChecked())

    @patch("src.ui.main_window.QMessageBox.information")
    def test_background_update_results_populate_badges_and_page(
        self, information: Mock
    ) -> None:
        manifest = SimpleNamespace(
            latest_version="2.0.0",
            minimum_hub_version=None,
            release_notes_url="https://example.com/notes",
        )
        app = SimpleNamespace(
            appId="captiona",
            name="Captiona",
            version="1.0.0",
            app_root="apps/captiona",
        )
        self.window._pending_update_checks = {"captiona"}
        self.window._show_update_check_result = True

        with (
            patch.object(
                self.window.runtime.app_manager,
                "get_installed_apps",
                return_value=[app],
            ),
            patch.object(
                self.window.runtime.app_manager,
                "get_app",
                return_value=app,
            ),
        ):
            self.window._apply_update_check_results(
                {"captiona": manifest}, {}
            )
            self.window._render_updates()

        self.assertEqual(
            self.window._update_available, {"captiona": "2.0.0"}
        )
        update_buttons = [
            button
            for button in self.window.updates_page.findChildren(QPushButton)
            if button.text() == "Update"
        ]
        self.assertEqual(len(update_buttons), 1)
        self.assertFalse(self.window.updates_badge.isHidden())
        information.assert_called_once()


if __name__ == "__main__":
    unittest.main()
