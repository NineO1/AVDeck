"""Main application window for the AVDeck hub."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class MainWindow(QMainWindow):
    """Minimal AVDeck shell shown after runtime initialization."""

    def __init__(self, runtime: Any) -> None:
        super().__init__()
        self.runtime = runtime
        self.hub_config = runtime.hub_config

        try:
            from ..core.app_manager import AppUninstallError
            from ..core.app_manager import AppUpdateError
            from ..core.app_package import AppPackageError
            from ..core.update_client import UpdateClient, UpdateClientError
            from .theme_manager import get_theme_manager
            from ..utils.path_resolver import get_resolver
        except ImportError:
            from src.core.app_manager import (
                AppUninstallError,
                AppUpdateError,
            )
            from src.core.app_package import AppPackageError
            from src.core.update_client import UpdateClient, UpdateClientError
            from src.ui.theme_manager import get_theme_manager
            from src.utils.path_resolver import get_resolver

        self.theme_manager = get_theme_manager()
        self.theme = self.theme_manager.theme
        colors = self.theme["colors"]
        ui = self.hub_config["ui"]
        layout = self.theme["layout"]
        self.setObjectName("AVDeckMainWindow")
        self.setWindowTitle(self.hub_config["hub"]["name"])
        self.resize(ui["windowWidth"], ui["windowHeight"])
        self._app_uninstall_error = AppUninstallError
        self._app_update_error = AppUpdateError
        self._app_package_error = AppPackageError
        self._update_client_error = UpdateClientError
        self.update_client = UpdateClient()
        self._app_card_controls: dict[
            str,
            tuple[
                QPushButton,
                QPushButton | None,
                QPushButton | None,
            ],
        ] = {}
        self.resolver = get_resolver()
        self.assets_path = Path(self.resolver.get_path("assets"))
        hub_icon = self.assets_path / "Hub-ico.ico"
        hub_logo = self.assets_path / "AVDeck main.jpeg"
        if hub_icon.exists():
            self.setWindowIcon(QIcon(str(hub_icon)))

        central = QWidget(self)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(
            layout["spacing"]["lg"],
            layout["spacing"]["lg"],
            layout["spacing"]["lg"],
            layout["spacing"]["lg"],
        )
        root_layout.setSpacing(layout["spacing"]["md"])

        header = QFrame(central)
        header.setObjectName("BrandHeader")
        header_layout = QVBoxLayout(header)
        header_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        logo_label = QLabel(header)
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if hub_logo.exists():
            pixmap = QPixmap(str(hub_logo))
            logo_label.setPixmap(
                pixmap.scaled(
                    180,
                    180,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        else:
            logo_label.setText("AVDeck")

        title_label = QLabel("AVDeck", header)
        title_label.setObjectName("BrandTitle")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        header_layout.addWidget(logo_label)
        header_layout.addWidget(title_label)
        root_layout.addWidget(header)

        apps_scroll = QScrollArea(central)
        apps_scroll.setObjectName("AppsScroll")
        apps_scroll.setWidgetResizable(True)
        apps_container = QWidget(apps_scroll)
        self.apps_layout = QGridLayout(apps_container)
        self.apps_layout.setContentsMargins(0, 0, 0, 0)
        self.apps_layout.setSpacing(layout["spacing"]["md"])

        apps_scroll.setWidget(apps_container)
        root_layout.addWidget(apps_scroll, 1)

        self.status_label = QLabel(central)
        self.status_label.setObjectName("StatusBar")
        root_layout.addWidget(self.status_label)

        self.setCentralWidget(central)
        self._build_menu()
        self._apply_theme(colors)
        self.refresh_apps()
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(1000)
        self._status_timer.timeout.connect(self._refresh_runtime_status)
        self._status_timer.start()

    def _create_app_card(self, app: Any, assets_path: Path) -> QFrame:
        card = QFrame()
        card.setObjectName("AppCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 12, 12, 12)

        logo = assets_path / f"{app.name}-main.jpeg"
        icon = assets_path / f"{app.name}-ico.ico"

        logo_label = QLabel(card)
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_pixmap = QPixmap(str(logo)) if logo.exists() else QPixmap()
        if not logo_pixmap.isNull():
            logo_label.setPixmap(
                logo_pixmap.scaled(
                    100,
                    100,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        else:
            logo_label.setText(app.name)

        name_label = QLabel(app.name, card)
        name_label.setObjectName("AppName")
        name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        card_layout.addWidget(logo_label)
        card_layout.addWidget(name_label)

        open_button = QPushButton("Open", card)
        open_button.setObjectName("OpenButton")
        open_button.clicked.connect(
            lambda _checked=False, app_id=app.appId: self.request_launch(
                app_id
            )
        )
        card_layout.addWidget(open_button)

        update_button = None
        uninstall_button = None
        if self._is_avdeck_managed(app):
            update_button = QPushButton("Check for updates", card)
            update_button.setObjectName("UpdateButton")
            update_button.clicked.connect(
                lambda _checked=False, app_id=app.appId: self.request_update(
                    app_id
                )
            )
            card_layout.addWidget(update_button)

            uninstall_button = QPushButton("Uninstall", card)
            uninstall_button.setObjectName("UninstallButton")
            uninstall_button.clicked.connect(
                lambda _checked=False, app_id=app.appId: self.request_uninstall(
                    app_id
                )
            )
            card_layout.addWidget(uninstall_button)

        if icon.exists():
            card.setProperty("iconPath", str(icon))

        self._app_card_controls[app.appId] = (
            open_button,
            update_button,
            uninstall_button,
        )
        self._sync_app_card_controls(app.appId)
        return card

    def _is_avdeck_managed(self, app: Any) -> bool:
        app_root = Path(app.app_root)
        if not app_root.is_absolute():
            app_root = Path(self.resolver.get_path("apps")) / app_root
        return (app_root / ".avdeck-install.json").is_file()

    def refresh_apps(self) -> None:
        """Rebuild app cards after an install or uninstall."""
        self._app_card_controls.clear()
        while self.apps_layout.count():
            item = self.apps_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        apps = self.runtime.app_manager.get_installed_apps()
        if apps:
            columns = self.theme["layout"]["appCardColumns"]
            for index, app in enumerate(apps):
                self.apps_layout.addWidget(
                    self._create_app_card(app, self.assets_path),
                    index // columns,
                    index % columns,
                )
        else:
            empty = QLabel("No apps installed")
            empty.setObjectName("EmptyState")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setText(
                "AVDeck is ready.\nApps can be installed from the Hub."
            )
            self.apps_layout.addWidget(empty, 0, 0)

        self.status_label.setText(f"{len(apps)} app(s) installed")

    def request_launch(self, app_id: str) -> bool:
        """Launch an installed app from its card."""
        app = self.runtime.app_manager.get_app(app_id)
        if app is None:
            QMessageBox.warning(
                self, "Launch failed", f"App {app_id} is not installed."
            )
            return False

        if self.runtime.app_manager.is_app_running(app_id):
            self._sync_app_card_controls(app_id)
            return False

        if not self.runtime.app_manager.launch_app(app_id):
            QMessageBox.warning(
                self,
                "Launch failed",
                (
                    f"{app.name} could not be started. See "
                    "shared/data/logs/avdeck.log for details."
                ),
            )
            return False

        self._sync_app_card_controls(app_id)
        return True

    def open_settings(self) -> None:
        """Open Hub-only settings without entering an app workspace."""
        try:
            from .components.settings_panel import SettingsPanel
            from ..core.config_manager import get_config_manager
        except ImportError:
            from src.ui.components.settings_panel import SettingsPanel
            from src.core.config_manager import get_config_manager

        dialog = SettingsPanel(
            self,
            get_config_manager(),
            self.theme_manager,
            self._settings_saved,
        )
        dialog.exec()

    def _settings_saved(
        self, hub_config: dict[str, Any], theme: dict[str, Any]
    ) -> None:
        self.hub_config = hub_config
        self.theme = theme
        self.resize(
            hub_config["ui"]["windowWidth"],
            hub_config["ui"]["windowHeight"],
        )
        self._apply_theme(theme["colors"])
        self.refresh_apps()

    def _sync_app_card_controls(self, app_id: str) -> None:
        controls = self._app_card_controls.get(app_id)
        if controls is None:
            return

        open_button, update_button, uninstall_button = controls
        running = self.runtime.app_manager.is_app_running(app_id)
        open_button.setText("Running" if running else "Open")
        open_button.setEnabled(not running)
        if update_button is not None:
            update_button.setEnabled(not running)
        if uninstall_button is not None:
            uninstall_button.setEnabled(not running)

    def _refresh_runtime_status(self) -> None:
        self.runtime.app_manager.refresh_process_states()
        for app_id in list(self._app_card_controls):
            self._sync_app_card_controls(app_id)

    def request_install(self) -> None:
        """Ask for an AVDeck package and install it."""
        package_path, _ = QFileDialog.getOpenFileName(
            self,
            "Install an AVDeck app",
            "",
            "AVDeck packages (*.avdapp);;All files (*)",
        )
        if package_path:
            self.install_package(package_path)

    def install_package(self, package_path: str) -> bool:
        """Install a selected package and report the result."""
        try:
            app = self.runtime.app_manager.install_app(package_path)
        except (self._app_package_error, OSError, ValueError) as exc:
            QMessageBox.warning(self, "Installation failed", str(exc))
            return False

        self.refresh_apps()
        QMessageBox.information(
            self,
            "Installation complete",
            f"{app.name} {app.version} is now installed.",
        )
        return True

    def request_uninstall(self, app_id: str) -> bool:
        """Confirm and uninstall an AVDeck-managed app."""
        response = QMessageBox.question(
            self,
            "Uninstall app",
            (
                f"Uninstall {app_id}?\n\n"
                "Your projects and exported files will be preserved."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if response != QMessageBox.StandardButton.Yes:
            return False

        try:
            self.runtime.app_manager.uninstall_app(app_id)
        except (self._app_uninstall_error, OSError, ValueError) as exc:
            QMessageBox.warning(self, "Uninstall failed", str(exc))
            return False

        self.refresh_apps()
        QMessageBox.information(
            self,
            "Uninstall complete",
            f"{app_id} was removed from AVDeck. Shared data was preserved.",
        )
        return True

    def request_update(self, app_id: str) -> bool:
        """Check, confirm, download, and apply one app update."""
        app = self.runtime.app_manager.get_app(app_id)
        if app is None:
            QMessageBox.warning(
                self, "Update failed", f"App {app_id} is not installed."
            )
            return False

        package_path: Path | None = None
        try:
            available = self.update_client.check_app(app_id)
            if available is None:
                QMessageBox.information(
                    self,
                    "Updates unavailable",
                    (
                        "Online updates are disabled or this app has no "
                        "configured update source."
                    ),
                )
                return False

            available_version = self._version_tuple(
                available.latest_version
            )
            installed_version = self._version_tuple(app.version)
            if available_version <= installed_version:
                QMessageBox.information(
                    self,
                    "No update available",
                    f"{app.name} is already at version {app.version}.",
                )
                return False

            if available.minimum_hub_version:
                hub_version = self._version_tuple(
                    (Path(self.resolver.get_base_path()) / "VERSION")
                    .read_text(encoding="utf-8-sig")
                    .strip()
                )
                if hub_version < self._version_tuple(
                    available.minimum_hub_version
                ):
                    QMessageBox.warning(
                        self,
                        "AVDeck update required",
                        (
                            f"{app.name} {available.latest_version} requires "
                            f"AVDeck {available.minimum_hub_version}."
                        ),
                    )
                    return False

            if not self._confirm_available_update(app, available):
                return False

            downloaded = self.update_client.download_app(app_id)
            if downloaded is None:
                raise self._update_client_error(
                    "The update source became unavailable"
                )
            package_path = downloaded.package_path

            if (
                downloaded.manifest.latest_version
                != available.latest_version
                and not self._confirm_available_update(
                    app, downloaded.manifest
                )
            ):
                return False

            updated = self.runtime.app_manager.update_app(
                app_id, package_path
            )
        except (
            self._update_client_error,
            self._app_update_error,
            self._app_package_error,
            OSError,
            ValueError,
        ) as exc:
            QMessageBox.warning(self, "Update failed", str(exc))
            return False
        finally:
            if package_path is not None:
                package_path.unlink(missing_ok=True)

        self.refresh_apps()
        QMessageBox.information(
            self,
            "Update complete",
            f"{updated.name} was updated to version {updated.version}.",
        )
        return True

    def _confirm_available_update(self, app: Any, available: Any) -> bool:
        response = QMessageBox.question(
            self,
            "Install app update",
            (
                f"Update {app.name} from {app.version} to "
                f"{available.latest_version}?\n\n"
                f"Release notes:\n{available.release_notes_url}"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return response == QMessageBox.StandardButton.Yes

    @staticmethod
    def _version_tuple(version: str) -> tuple[int, int, int]:
        parts = version.strip().split(".")
        if len(parts) != 3 or any(not part.isdigit() for part in parts):
            raise ValueError(f"Invalid semantic version: {version!r}")
        return tuple(int(part) for part in parts)

    def _build_menu(self) -> None:
        menu_bar = self.menuBar()

        app_menu = menu_bar.addMenu("App")
        install_action = QAction("Install App", self)
        install_action.triggered.connect(self.request_install)
        app_menu.addAction(install_action)

        settings_menu = menu_bar.addMenu("Settings")
        hub_settings_action = QAction("Hub Settings", self)
        hub_settings_action.triggered.connect(self.open_settings)
        settings_menu.addAction(hub_settings_action)

        help_menu = menu_bar.addMenu("Help")
        guidance_action = QAction("App Guidance", self)
        guidance_action.setEnabled(False)
        help_menu.addAction(guidance_action)

    def _apply_theme(self, colors: dict[str, str]) -> None:
        font_family = self.theme["typography"]["fontFamily"]
        font_size = self.theme["typography"]["fontSize"]["default"]

        self.setStyleSheet(
            f"""
            QMainWindow {{
                background: {colors["background"]};
                color: {colors["text"]};
                font-family: "{font_family}";
                font-size: {font_size}pt;
            }}
            #BrandHeader {{
                background: {colors["primary"]};
                border: 1px solid {colors["border"]};
                border-radius: 10px;
                padding: 12px;
            }}
            #BrandTitle {{
                color: {colors["text"]};
                font-size: 22pt;
                font-weight: 600;
            }}
            #AppsScroll {{
                border: none;
                background: {colors["background"]};
            }}
            #AppCard {{
                background: {colors["secondary"]};
                border: 1px solid {colors["border"]};
                border-radius: 10px;
            }}
            #AppName {{
                color: {colors["text"]};
                font-size: 12pt;
                font-weight: 600;
            }}
            #UninstallButton {{
                color: {colors["text"]};
                background: {colors["primary"]};
                border: 1px solid {colors["border"]};
                border-radius: 6px;
                padding: 6px;
            }}
            #OpenButton {{
                color: {colors["text"]};
                background: {colors["primary"]};
                border: 1px solid {colors["border"]};
                border-radius: 6px;
                padding: 6px;
            }}
            #UpdateButton {{
                color: {colors["text"]};
                background: {colors["accent"]};
                border: 1px solid {colors["accent"]};
                border-radius: 6px;
                padding: 6px;
            }}
            #EmptyState, #StatusBar {{
                color: {colors["textSecondary"]};
            }}
            """
        )