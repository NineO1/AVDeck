"""Main application window for the AVDeck hub."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PyQt6.QtCore import Qt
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
        self.theme = runtime.theme_config

        colors = self.theme["colors"]
        ui = self.hub_config["ui"]
        layout = self.theme["layout"]

        self.setObjectName("AVDeckMainWindow")
        self.setWindowTitle(self.hub_config["hub"]["name"])
        self.resize(ui["windowWidth"], ui["windowHeight"])

        try:
            from ..core.app_manager import AppUninstallError
            from ..core.app_package import AppPackageError
            from ..utils.path_resolver import get_resolver
        except ImportError:
            from src.core.app_manager import AppUninstallError
            from src.core.app_package import AppPackageError
            from src.utils.path_resolver import get_resolver

        self._app_uninstall_error = AppUninstallError
        self._app_package_error = AppPackageError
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

        if self._is_avdeck_managed(app):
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

        return card

    def _is_avdeck_managed(self, app: Any) -> bool:
        app_root = Path(app.app_root)
        if not app_root.is_absolute():
            app_root = Path(self.resolver.get_path("apps")) / app_root
        return (app_root / ".avdeck-install.json").is_file()

    def refresh_apps(self) -> None:
        """Rebuild app cards after an install or uninstall."""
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

    def _build_menu(self) -> None:
        menu_bar = self.menuBar()

        app_menu = menu_bar.addMenu("App")
        install_action = QAction("Install App", self)
        install_action.triggered.connect(self.request_install)
        app_menu.addAction(install_action)

        settings_menu = menu_bar.addMenu("Settings")
        hub_settings_action = QAction("Hub Settings", self)
        hub_settings_action.setEnabled(False)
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
            #EmptyState, #StatusBar {{
                color: {colors["textSecondary"]};
            }}
            """
        )