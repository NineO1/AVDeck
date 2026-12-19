"""Application shell for the AVDeck Hub."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PyQt6.QtCore import QEvent, QPoint, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QIcon, QMouseEvent
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


class UpdateCheckWorker(QThread):
    """Fetch update metadata away from the Hub event loop."""

    results_ready = pyqtSignal(object, object)

    def __init__(
        self, update_client: Any, installed_versions: dict[str, str]
    ) -> None:
        super().__init__()
        self._update_client = update_client
        self._installed_versions = installed_versions

    def run(self) -> None:
        available, failures = self._update_client.check_available_apps(
            self._installed_versions
        )
        self.results_ready.emit(available, failures)


class MainWindow(QMainWindow):
    """Frameless AVDeck client for installing and launching independent apps."""

    def __init__(self, runtime: Any) -> None:
        super().__init__()
        self.runtime = runtime
        self.hub_config = runtime.hub_config
        self._drag_offset: QPoint | None = None
        self._active_filter = "all"
        self._update_available: dict[str, str] = {}
        self._update_manifests: dict[str, Any] = {}
        self._update_check_errors: dict[str, str] = {}
        self._pending_update_checks: set[str] = set()
        self._update_check_worker: UpdateCheckWorker | None = None
        self._show_update_check_result = False
        self._app_card_controls: dict[str, dict[str, Any]] = {}

        try:
            from ..core.app_manager import AppUninstallError, AppUpdateError
            from ..core.app_package import AppPackageError
            from ..core.config_manager import get_config_manager
            from ..core.update_client import UpdateClient, UpdateClientError
            from .theme_manager import get_theme_manager
            from .components.settings_panel import SettingsPanel
            from ..utils.path_resolver import get_resolver
        except ImportError:
            from src.core.app_manager import AppUninstallError, AppUpdateError
            from src.core.app_package import AppPackageError
            from src.core.config_manager import get_config_manager
            from src.core.update_client import UpdateClient, UpdateClientError
            from src.ui.theme_manager import get_theme_manager
            from src.ui.components.settings_panel import SettingsPanel
            from src.utils.path_resolver import get_resolver

        self._app_uninstall_error = AppUninstallError
        self._app_update_error = AppUpdateError
        self._app_package_error = AppPackageError
        self._update_client_error = UpdateClientError
        self.theme_manager = get_theme_manager()
        self.theme = self.theme_manager.theme
        self.config_manager = get_config_manager()
        self.catalog = self.config_manager.load_config("catalog")["apps"]
        self.update_client = UpdateClient()
        self.resolver = get_resolver()
        self.assets_path = Path(self.resolver.get_path("assets"))

        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setObjectName("AVDeckMainWindow")
        self.setWindowTitle("AVDeck")
        ui = self.hub_config["ui"]
        self.resize(ui["windowWidth"], ui["windowHeight"])
        self.setMinimumSize(900, 600)
        hub_icon = self.assets_path / "Hub-ico.ico"
        if hub_icon.exists():
            self.setWindowIcon(QIcon(str(hub_icon)))

        shell = QFrame(self)
        shell.setObjectName("WindowShell")
        shell_layout = QVBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        self.title_bar = self._create_title_bar(shell)
        self.title_bar.installEventFilter(self)
        shell_layout.addWidget(self.title_bar)

        content = QWidget(shell)
        content_layout = QHBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        self.sidebar = self._create_sidebar(content)
        content_layout.addWidget(self.sidebar)

        self.pages = QStackedWidget(content)
        self.pages.setObjectName("MainPages")
        self.apps_page = self._create_apps_page()
        self.updates_page = self._create_updates_page()
        self.settings_page = SettingsPanel(
            self,
            self.config_manager,
            self.theme_manager,
            self._settings_saved,
        )
        self.pages.addWidget(self.apps_page)
        self.pages.addWidget(self.updates_page)
        self.pages.addWidget(self.settings_page)
        content_layout.addWidget(self.pages, 1)
        shell_layout.addWidget(content, 1)

        self.setCentralWidget(shell)
        self._apply_theme()
        self.refresh_apps()
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(1000)
        self._status_timer.timeout.connect(self._refresh_runtime_status)
        self._status_timer.start()
        QTimer.singleShot(0, self._check_updates_on_startup)

    def _create_title_bar(self, parent: QWidget) -> QFrame:
        layout_config = self.theme["layout"]
        bar = QFrame(parent)
        bar.setObjectName("TitleBar")
        bar.setFixedHeight(layout_config["topBarHeight"])
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 0, 10, 0)
        row.setSpacing(16)

        brand = QWidget(bar)
        brand.setFixedWidth(layout_config["sidebarWidth"] - 16)
        brand_layout = QHBoxLayout(brand)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(10)
        icon_label = QLabel(brand)
        icon_label.setObjectName("HubIcon")
        icon_label.setFixedSize(28, 28)
        icon = self.assets_path / "Hub-ico.ico"
        if icon.exists():
            icon_label.setPixmap(
                QIcon(str(icon)).pixmap(28, 28)
            )
        else:
            icon_label.setText("A")
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_name = QLabel("AVDeck", brand)
        brand_name.setObjectName("HubName")
        brand_layout.addWidget(icon_label)
        brand_layout.addWidget(brand_name)
        brand_layout.addStretch(1)
        row.addWidget(brand)

        self.search_input = QLineEdit(bar)
        self.search_input.setObjectName("SearchInput")
        self.search_input.setFixedWidth(layout_config["searchWidth"])
        self.search_input.setPlaceholderText(
            "Search apps, tutorials, and tools..."
        )
        self.search_input.textChanged.connect(self.refresh_apps)
        row.addWidget(self.search_input, 0, Qt.AlignmentFlag.AlignCenter)
        row.addStretch(1)

        self.updates_badge = QLabel("0", bar)
        self.updates_badge.setObjectName("UpdatesBadge")
        self.updates_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.updates_badge.setVisible(False)
        row.addWidget(self.updates_badge)

        refresh_button = QToolButton(bar)
        refresh_button.setObjectName("TitleAction")
        refresh_button.setText("↻")
        refresh_button.setToolTip("Check for available updates")
        refresh_button.clicked.connect(self._open_and_check_updates)
        row.addWidget(refresh_button)

        for label, action in (
            ("−", self.showMinimized),
            ("□", self._toggle_maximized),
            ("×", self.close),
        ):
            button = QToolButton(bar)
            button.setObjectName(
                "CloseButton" if label == "×" else "WindowButton"
            )
            button.setText(label)
            button.clicked.connect(action)
            row.addWidget(button)
        return bar

    def _create_sidebar(self, parent: QWidget) -> QFrame:
        sidebar = QFrame(parent)
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(self.theme["layout"]["sidebarWidth"])
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        self.apps_nav = self._nav_button("Apps", "apps")
        self.updates_nav = self._nav_button("Updates", "updates")
        layout.addWidget(self.apps_nav)
        layout.addWidget(self.updates_nav)
        layout.addStretch(1)

        self.settings_nav = QPushButton("Settings", sidebar)
        self.settings_nav.setObjectName("SettingsNav")
        self.settings_nav.setCheckable(True)
        self.settings_nav.clicked.connect(self.open_settings)
        layout.addWidget(self.settings_nav)
        return sidebar

    def _nav_button(self, text: str, page: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("NavButton")
        button.setCheckable(True)
        button.clicked.connect(lambda: self._navigate(page))
        button.setProperty("active", page == "apps")
        button.setChecked(page == "apps")
        return button

    def _create_apps_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("MainCanvas")
        layout = QVBoxLayout(page)
        padding = self.theme["layout"]["windowPadding"]
        layout.setContentsMargins(padding, padding, padding, padding)
        layout.setSpacing(14)

        heading_row = QHBoxLayout()
        heading_text = QVBoxLayout()
        heading_text.setSpacing(2)
        self.page_title = QLabel("All Apps", page)
        self.page_title.setObjectName("PageTitle")
        self.page_subtitle = QLabel("5 apps total", page)
        self.page_subtitle.setObjectName("PageSubtitle")
        heading_text.addWidget(self.page_title)
        heading_text.addWidget(self.page_subtitle)
        heading_row.addLayout(heading_text)
        heading_row.addStretch(1)

        self.filter_buttons: dict[str, QPushButton] = {}
        for key, label in (
            ("all", "All"),
            ("installed", "Installed"),
            ("updates", "Updates"),
            ("categories", "Categories"),
        ):
            button = QPushButton(label, page)
            button.setObjectName("FilterButton")
            button.setCheckable(True)
            button.setProperty("active", key == "all")
            button.clicked.connect(
                lambda _checked=False, value=key: self._set_filter(value)
            )
            self.filter_buttons[key] = button
            heading_row.addWidget(button)
        layout.addLayout(heading_row)

        scroll = QScrollArea(page)
        scroll.setObjectName("AppsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        rows = QWidget(scroll)
        self.apps_layout = QVBoxLayout(rows)
        self.apps_layout.setContentsMargins(0, 0, 0, 0)
        self.apps_layout.setSpacing(10)
        self.apps_layout.addStretch(1)
        scroll.setWidget(rows)
        layout.addWidget(scroll, 1)
        return page

    def _create_updates_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("MainCanvas")
        layout = QVBoxLayout(page)
        padding = self.theme["layout"]["windowPadding"]
        layout.setContentsMargins(padding, padding, padding, padding)
        layout.setSpacing(12)

        title = QLabel("Updates", page)
        title.setObjectName("PageTitle")
        subtitle = QLabel(
            "Verified update metadata only. Packages download after you confirm.",
            page,
        )
        subtitle.setObjectName("PageSubtitle")
        heading_row = QHBoxLayout()
        heading_text = QVBoxLayout()
        heading_text.addWidget(title)
        heading_text.addWidget(subtitle)
        heading_row.addLayout(heading_text)
        heading_row.addStretch(1)
        self.check_updates_button = QPushButton("Check for updates", page)
        self.check_updates_button.setObjectName("SecondaryButton")
        self.check_updates_button.clicked.connect(
            lambda: self.check_for_updates(show_result=True)
        )
        heading_row.addWidget(self.check_updates_button)
        self.updates_empty = QLabel(
            "No app updates have been checked yet.",
            page,
        )
        self.updates_empty.setObjectName("EmptyState")
        self.updates_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addLayout(heading_row)
        self.updates_list = QVBoxLayout()
        self.updates_list.setContentsMargins(0, 8, 0, 0)
        self.updates_list.setSpacing(10)
        self.updates_list.addWidget(self.updates_empty)
        self.updates_list.addStretch(1)
        layout.addLayout(self.updates_list, 1)
        return page

    def _create_app_card(
        self, catalog_app: dict[str, Any], installed: Any | None
    ) -> QFrame:
        app_id = catalog_app["appId"]
        card = QFrame()
        card.setObjectName("AppCard")
        card.setMinimumHeight(self.theme["layout"]["appRowHeight"])
        card.setMaximumHeight(self.theme["layout"]["appRowHeight"])
        row = QHBoxLayout(card)
        row.setContentsMargins(16, 12, 16, 12)
        row.setSpacing(16)

        identity = QHBoxLayout()
        identity.setSpacing(12)
        icon = QLabel(card)
        icon.setObjectName("AppIcon")
        icon.setFixedSize(
            self.theme["layout"]["appIconSize"],
            self.theme["layout"]["appIconSize"],
        )
        icon_path = self.assets_path / catalog_app["icon"]
        if icon_path.exists():
            icon.setPixmap(
                QIcon(str(icon_path)).pixmap(
                    self.theme["layout"]["appIconSize"],
                    self.theme["layout"]["appIconSize"],
                )
            )
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)

        names = QVBoxLayout()
        names.setSpacing(2)
        name = QLabel(catalog_app["name"], card)
        name.setObjectName("AppName")
        subtitle = QLabel(catalog_app["subtitle"], card)
        subtitle.setObjectName("AppSubtitle")
        names.addWidget(name)
        names.addWidget(subtitle)
        identity.addWidget(icon)
        identity.addLayout(names)
        identity_widget = QWidget(card)
        identity_widget.setLayout(identity)
        identity_widget.setFixedWidth(230)
        row.addWidget(identity_widget)

        version = installed.version if installed is not None else "—"
        metadata = QLabel(
            f"v{version}  •  {catalog_app['category']}",
            card,
        )
        metadata.setObjectName("AppMetadata")
        row.addWidget(metadata, 1)

        controls: dict[str, Any] = {}
        if installed is None:
            install = QPushButton("Install", card)
            install.setObjectName("OutlineButton")
            install.clicked.connect(self.request_install)
            row.addWidget(install)
        else:
            update_version = self._update_available.get(app_id)
            if update_version:
                badge = QLabel("Update Available", card)
                badge.setObjectName("UpdateBadge")
                update = QPushButton("Update", card)
                update.setObjectName("PrimaryButton")
                update.clicked.connect(
                    lambda _checked=False, value=app_id: self.request_update(
                        value
                    )
                )
                controls["update"] = update
                row.addWidget(badge)
                row.addWidget(update)
            else:
                badge = QLabel("Installed", card)
                badge.setObjectName("InstalledBadge")
                row.addWidget(badge)
                open_button = QPushButton("Open", card)
                open_button.setObjectName("SecondaryButton")
                open_button.clicked.connect(
                    lambda _checked=False, value=app_id: self.request_launch(
                        value
                    )
                )
                controls["open"] = open_button
                row.addWidget(open_button)

            overflow = QToolButton(card)
            overflow.setObjectName("OverflowButton")
            overflow.setText("•••")
            overflow.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            menu = QMenu(overflow)
            if update_version:
                open_action = QAction("Open", overflow)
                open_action.triggered.connect(
                    lambda _checked=False, value=app_id: self.request_launch(
                        value
                    )
                )
                menu.addAction(open_action)
                controls["open_action"] = open_action
            check_action = QAction("Check for updates", overflow)
            check_action.triggered.connect(
                lambda _checked=False, value=app_id: self.check_for_updates(
                    show_result=True, app_ids=[value]
                )
            )
            controls["check_action"] = check_action
            menu.addAction(check_action)
            if self._is_avdeck_managed(installed):
                uninstall_action = QAction("Uninstall", overflow)
                uninstall_action.triggered.connect(
                    lambda _checked=False, value=app_id: self.request_uninstall(
                        value
                    )
                )
                controls["uninstall_action"] = uninstall_action
                menu.addAction(uninstall_action)
            overflow.setMenu(menu)
            row.addWidget(overflow)

        self._app_card_controls[app_id] = controls
        self._sync_app_card_controls(app_id)
        return card

    def _is_avdeck_managed(self, app: Any) -> bool:
        app_root = Path(app.app_root)
        if not app_root.is_absolute():
            app_root = Path(self.resolver.get_path("apps")) / app_root
        return (app_root / ".avdeck-install.json").is_file()

    def refresh_apps(self, *_args: Any) -> None:
        """Rebuild the five-row catalog from current registry state."""
        self._app_card_controls.clear()
        while self.apps_layout.count() > 1:
            item = self.apps_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        installed = {
            app.appId: app
            for app in self.runtime.app_manager.get_installed_apps()
        }
        catalog = [dict(item) for item in self.catalog]
        catalog_ids = {item["appId"] for item in catalog}
        for app in installed.values():
            if app.appId not in catalog_ids:
                catalog.append(
                    {
                        "appId": app.appId,
                        "name": app.name,
                        "subtitle": "AVDeck App",
                        "category": "Tools",
                        "icon": f"{app.name}-ico.ico",
                    }
                )

        search = self.search_input.text().strip().casefold()
        visible = []
        for item in catalog:
            app_id = item["appId"]
            if self._active_filter == "installed" and app_id not in installed:
                continue
            if self._active_filter == "updates" and app_id not in self._update_available:
                continue
            haystack = " ".join(
                (
                    item["name"],
                    item["subtitle"],
                    item["category"],
                    app_id,
                )
            ).casefold()
            if search and search not in haystack:
                continue
            visible.append(item)

        if self._active_filter == "categories":
            visible.sort(key=lambda item: (item["category"], item["name"]))

        for index, item in enumerate(visible):
            self.apps_layout.insertWidget(
                index,
                self._create_app_card(item, installed.get(item["appId"])),
            )

        if not visible:
            empty = QLabel("No matching apps", self.apps_page)
            empty.setObjectName("EmptyState")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.apps_layout.insertWidget(0, empty)

        self.page_subtitle.setText(
            f"{len(catalog)} apps total • {len(installed)} installed"
        )
        self.filter_buttons["updates"].setText(
            f"Updates ({len(self._update_available)})"
        )
        self._refresh_update_badges()

    def _set_filter(self, filter_name: str) -> None:
        self._active_filter = filter_name
        for key, button in self.filter_buttons.items():
            active = key == filter_name
            button.setProperty("active", active)
            button.setChecked(active)
            button.style().unpolish(button)
            button.style().polish(button)
        self.refresh_apps()

    def _navigate(self, page: str) -> None:
        if page == "apps":
            self.pages.setCurrentWidget(self.apps_page)
            self.apps_nav.setChecked(True)
            self.updates_nav.setChecked(False)
            self._set_nav_active(self.apps_nav, True)
            self._set_nav_active(self.updates_nav, False)
            self.settings_nav.setChecked(False)
            self._set_nav_active(self.settings_nav, False)
        elif page == "updates":
            self.pages.setCurrentWidget(self.updates_page)
            self.apps_nav.setChecked(False)
            self.updates_nav.setChecked(True)
            self._set_nav_active(self.apps_nav, False)
            self._set_nav_active(self.updates_nav, True)
            self.settings_nav.setChecked(False)
            self._set_nav_active(self.settings_nav, False)
            self._refresh_update_badges()
        elif page == "settings":
            self.pages.setCurrentWidget(self.settings_page)
            self.apps_nav.setChecked(False)
            self.updates_nav.setChecked(False)
            self.settings_nav.setChecked(True)
            self._set_nav_active(self.apps_nav, False)
            self._set_nav_active(self.updates_nav, False)
            self._set_nav_active(self.settings_nav, True)

    @staticmethod
    def _set_nav_active(button: QPushButton, active: bool) -> None:
        button.setProperty("active", active)
        button.style().unpolish(button)
        button.style().polish(button)

    def _refresh_update_badges(self) -> None:
        count = len(self._update_available)
        self.updates_badge.setText(str(count))
        self.updates_badge.setVisible(count > 0)
        if count:
            self.updates_empty.setText(
                f"{count} app update(s) are available. "
                "Review and install them below."
            )
            self._render_updates()
        elif self._update_check_errors:
            self.updates_empty.setText(
                "Some update sources could not be checked. "
                "Review the errors below."
            )
            self._render_updates()
        elif self._update_check_worker is not None:
            self.updates_empty.setText("Checking installed apps for updates...")
        else:
            self.updates_empty.setText(
                "No app updates are currently known. "
                "Use Check for updates to refresh."
            )
            self._render_updates()

    def _render_updates(self) -> None:
        while self.updates_list.count() > 2:
            item = self.updates_list.takeAt(1)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self.updates_empty.setVisible(
            not self._update_manifests and not self._update_check_errors
        )
        for app_id, manifest in self._update_manifests.items():
            card = QFrame(self.updates_page)
            card.setObjectName("AppCard")
            row = QHBoxLayout(card)
            row.setContentsMargins(16, 10, 16, 10)
            app = self.runtime.app_manager.get_app(app_id)
            app_name = app.name if app is not None else app_id
            installed_version = app.version if app is not None else "unknown"
            summary = QLabel(
                f"{app_name}  •  v{installed_version} → "
                f"v{manifest.latest_version}",
                card,
            )
            summary.setObjectName("AppName")
            row.addWidget(summary, 1)
            update_button = QPushButton("Update", card)
            update_button.setObjectName("PrimaryButton")
            update_button.clicked.connect(
                lambda _checked=False, value=app_id: self.request_update(value)
            )
            row.addWidget(update_button)
            self.updates_list.insertWidget(
                self.updates_list.count() - 1, card
            )
        for app_id, error in self._update_check_errors.items():
            label = QLabel(f"{app_id}: {error}", self.updates_page)
            label.setObjectName("EmptyState")
            self.updates_list.insertWidget(
                self.updates_list.count() - 1, label
            )

    def _open_and_check_updates(self) -> None:
        self._navigate("updates")
        self.check_for_updates()

    def _check_updates_on_startup(self) -> None:
        try:
            if self.update_client.updates_enabled():
                self.check_for_updates()
        except (self._update_client_error, OSError, ValueError) as exc:
            self._update_check_errors = {"updates": str(exc)}
            self._refresh_update_badges()

    def check_for_updates(
        self,
        show_result: bool = False,
        app_ids: list[str] | None = None,
    ) -> bool:
        """Start a non-blocking metadata-only check."""
        if self._update_check_worker is not None:
            return False
        try:
            if not self.update_client.updates_enabled():
                if show_result:
                    QMessageBox.information(
                        self,
                        "Updates unavailable",
                        "Online update checks are disabled in Settings.",
                    )
                return False
        except (self._update_client_error, OSError, ValueError) as exc:
            self._update_check_errors = {"updates": str(exc)}
            self._refresh_update_badges()
            if show_result:
                QMessageBox.warning(
                    self, "Check for updates", str(exc)
                )
            return False
        installed = {
            app.appId: app.version
            for app in self.runtime.app_manager.get_installed_apps()
            if app_ids is None or app.appId in app_ids
        }
        if not installed:
            if show_result:
                QMessageBox.information(
                    self,
                    "Check for updates",
                    "No matching installed apps are available to check.",
                )
            return False

        self._show_update_check_result = show_result
        self._pending_update_checks = set(installed)
        self.check_updates_button.setEnabled(False)
        self._update_check_errors.clear()
        worker = UpdateCheckWorker(self.update_client, installed)
        self._update_check_worker = worker
        worker.results_ready.connect(self._apply_update_check_results)
        worker.finished.connect(self._update_check_finished)
        worker.start()
        self._refresh_update_badges()
        return True

    def _apply_update_check_results(
        self, available: dict[str, Any], failures: dict[str, str]
    ) -> None:
        checked = set(self._pending_update_checks)
        self._update_available = {
            app_id: version
            for app_id, version in self._update_available.items()
            if app_id not in checked
        }
        self._update_manifests = {
            app_id: manifest
            for app_id, manifest in self._update_manifests.items()
            if app_id not in checked
        }
        self._update_available.update(
            {
                app_id: manifest.latest_version
                for app_id, manifest in available.items()
            }
        )
        self._update_manifests.update(available)
        self._update_check_errors = failures
        self.refresh_apps()
        if self._show_update_check_result and not failures:
            count = len(available)
            QMessageBox.information(
                self,
                "Check for updates",
                (
                    f"{count} update(s) available."
                    if count
                    else "All checked apps are up to date."
                ),
            )
        elif self._show_update_check_result:
            QMessageBox.warning(
                self,
                "Update check incomplete",
                (
                    f"{len(available)} update(s) found; "
                    f"{len(failures)} source(s) could not be checked."
                ),
            )

    def _update_check_finished(self) -> None:
        self.check_updates_button.setEnabled(True)
        worker = self._update_check_worker
        self._update_check_worker = None
        self._pending_update_checks.clear()
        self._show_update_check_result = False
        if worker is not None:
            worker.deleteLater()
        self._refresh_update_badges()

    def request_launch(self, app_id: str) -> bool:
        """Launch an independent app from its catalog row."""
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
                self.runtime.app_manager.last_launch_error
                or (
                    f"{app.name} could not be started. See "
                    "shared/data/logs/avdeck.log for details."
                ),
            )
            return False
        self._sync_app_card_controls(app_id)
        return True

    def open_settings(self) -> None:
        self._navigate("settings")

    def _settings_saved(
        self, hub_config: dict[str, Any], theme: dict[str, Any]
    ) -> None:
        self.hub_config = hub_config
        self.theme = theme
        self.resize(
            hub_config["ui"]["windowWidth"],
            hub_config["ui"]["windowHeight"],
        )
        self._apply_theme()
        if self.update_client.updates_enabled():
            self.refresh_apps()
            QTimer.singleShot(0, self.check_for_updates)
        else:
            self._update_available.clear()
            self._update_manifests.clear()
            self._update_check_errors.clear()
            self.refresh_apps()

    def _sync_app_card_controls(self, app_id: str) -> None:
        controls = self._app_card_controls.get(app_id, {})
        if not controls:
            return
        running = self.runtime.app_manager.is_app_running(app_id)
        open_button = controls.get("open")
        if open_button is not None:
            open_button.setText("Running" if running else "Open")
            open_button.setEnabled(not running)
        if controls.get("update") is not None:
            controls["update"].setEnabled(not running)
        if controls.get("check_action") is not None:
            controls["check_action"].setEnabled(not running)
        if controls.get("uninstall_action") is not None:
            controls["uninstall_action"].setEnabled(not running)

    def _refresh_runtime_status(self) -> None:
        self.runtime.app_manager.refresh_process_states()
        for app_id in list(self._app_card_controls):
            self._sync_app_card_controls(app_id)

    def request_install(self) -> None:
        package_path, _ = QFileDialog.getOpenFileName(
            self,
            "Install an AVDeck app",
            "",
            "AVDeck packages (*.avdapp);;All files (*)",
        )
        if package_path:
            self.install_package(package_path)

    def install_package(self, package_path: str) -> bool:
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
        self._update_available.pop(app_id, None)
        self._update_manifests.pop(app_id, None)
        self.refresh_apps()
        QMessageBox.information(
            self,
            "Uninstall complete",
            f"{app_id} was removed from AVDeck. Shared data was preserved.",
        )
        return True

    def request_update(self, app_id: str) -> bool:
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
                self._update_available.pop(app_id, None)
                self._update_manifests.pop(app_id, None)
                self.refresh_apps()
                QMessageBox.information(
                    self,
                    "Updates unavailable",
                    (
                        "Online updates are disabled or this app has no "
                        "configured update source."
                    ),
                )
                return False
            if self._version_tuple(available.latest_version) <= self._version_tuple(
                app.version
            ):
                self._update_available.pop(app_id, None)
                self._update_manifests.pop(app_id, None)
                self.refresh_apps()
                QMessageBox.information(
                    self,
                    "No update available",
                    f"{app.name} is already at version {app.version}.",
                )
                return False

            self._update_available[app_id] = available.latest_version
            self._update_manifests[app_id] = available
            self.refresh_apps()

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

        self._update_available.pop(app_id, None)
        self._update_manifests.pop(app_id, None)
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

    def _toggle_maximized(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def eventFilter(self, watched: Any, event: QEvent) -> bool:
        if watched is self.title_bar:
            if event.type() == QEvent.Type.MouseButtonDblClick:
                self._toggle_maximized()
                return True
            if event.type() == QEvent.Type.MouseButtonPress:
                mouse = event
                if isinstance(mouse, QMouseEvent) and (
                    mouse.button() == Qt.MouseButton.LeftButton
                ):
                    self._drag_offset = (
                        mouse.globalPosition().toPoint()
                        - self.frameGeometry().topLeft()
                    )
                    return True
            elif event.type() == QEvent.Type.MouseMove:
                mouse = event
                if (
                    self._drag_offset is not None
                    and not self.isMaximized()
                    and isinstance(mouse, QMouseEvent)
                ):
                    self.move(
                        mouse.globalPosition().toPoint() - self._drag_offset
                    )
                    return True
            elif event.type() == QEvent.Type.MouseButtonRelease:
                self._drag_offset = None
        return super().eventFilter(watched, event)

    def _apply_theme(self) -> None:
        colors = self.theme["colors"]
        layout = self.theme["layout"]
        font_family = self.theme["typography"]["fontFamily"]
        font_size = self.theme["typography"]["fontSize"]["default"]
        radius = layout["radius"]["large"]
        accent_end = colors.get("accentEnd", colors["accent"])
        self.title_bar.setFixedHeight(layout["topBarHeight"])
        self.sidebar.setFixedWidth(layout["sidebarWidth"])
        self.search_input.setFixedWidth(layout["searchWidth"])
        self.setStyleSheet(
            f"""
            QMainWindow {{
                background: {colors["background"]};
                color: {colors["text"]};
                font-family: "{font_family}";
                font-size: {font_size}pt;
            }}
            #WindowShell {{
                background: {colors["background"]};
                border: 1px solid {colors["border"]};
                border-radius: {radius}px;
            }}
            #TitleBar {{
                background: {colors["background"]};
                border-bottom: 1px solid {colors["border"]};
            }}
            #HubName {{
                color: {colors["text"]};
                font-size: 15px;
                font-weight: 700;
            }}
            #SearchInput {{
                background: #14141A;
                color: {colors["text"]};
                border: 1px solid {colors["border"]};
                border-radius: 10px;
                padding: 7px 12px;
                selection-background-color: {colors["accent"]};
            }}
            #SearchInput:focus {{
                border-color: {colors["accent"]};
            }}
            #TitleAction, #WindowButton, #CloseButton {{
                color: {colors["textSecondary"]};
                background: transparent;
                border: none;
                border-radius: 6px;
                min-width: 30px;
                min-height: 30px;
                font-size: 14px;
            }}
            #TitleAction:hover, #WindowButton:hover {{
                color: {colors["text"]};
                background: {colors["primary"]};
            }}
            #CloseButton:hover {{
                color: white;
                background: {colors["error"]};
            }}
            #UpdatesBadge {{
                color: white;
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 {colors["accent"]},
                    stop:1 {accent_end}
                );
                border-radius: 9px;
                min-width: 18px;
                min-height: 18px;
                font-size: 10px;
                font-weight: 700;
            }}
            #Sidebar {{
                background: {colors["background"]};
                border-right: 1px solid {colors["border"]};
            }}
            #NavButton, #SettingsNav {{
                color: {colors["textSecondary"]};
                background: transparent;
                border: none;
                border-left: 3px solid transparent;
                border-radius: 8px;
                padding: 11px 12px;
                text-align: left;
                font-size: 13px;
                font-weight: 500;
            }}
            #NavButton:hover, #SettingsNav:hover {{
                color: {colors["text"]};
                background: #191920;
            }}
            #NavButton[active="true"], #SettingsNav[active="true"] {{
                color: {colors["text"]};
                background: #1D1D27;
                border-left: 3px solid {colors["accent"]};
            }}
            #MainCanvas {{
                background: {colors["secondary"]};
            }}
            #PageTitle {{
                color: {colors["text"]};
                font-size: 23px;
                font-weight: 700;
            }}
            #PageSubtitle, #AppSubtitle, #AppMetadata {{
                color: {colors["textSecondary"]};
            }}
            #PageSubtitle {{
                font-size: 12px;
            }}
            #FilterButton {{
                color: {colors["textSecondary"]};
                background: transparent;
                border: none;
                border-radius: 7px;
                padding: 7px 10px;
            }}
            #FilterButton:hover {{
                color: {colors["text"]};
                background: {colors["primary"]};
            }}
            #FilterButton[active="true"] {{
                color: {colors["accent"]};
                background: #1D2930;
            }}
            #AppsScroll {{
                background: transparent;
                border: none;
            }}
            #AppsScroll > QWidget > QWidget {{
                background: transparent;
            }}
            #AppCard {{
                background: {colors["primary"]};
                border: 1px solid {colors["border"]};
                border-radius: 10px;
            }}
            #AppCard:hover {{
                border-color: #3A3A49;
            }}
            #AppIcon {{
                background: #17171E;
                border: 1px solid {colors["border"]};
                border-radius: 9px;
            }}
            #AppName {{
                color: {colors["text"]};
                font-size: 15px;
                font-weight: 700;
            }}
            #AppSubtitle, #AppMetadata {{
                font-size: 12px;
            }}
            #InstalledBadge, #UpdateBadge {{
                border-radius: 8px;
                padding: 4px 9px;
                font-size: 11px;
                font-weight: 500;
            }}
            #InstalledBadge {{
                color: #86E7C4;
                background: rgba(16, 185, 129, 0.15);
                border: 1px solid rgba(16, 185, 129, 0.25);
            }}
            #UpdateBadge {{
                color: {colors["accent"]};
                background: rgba(168, 85, 247, 0.12);
                border: 1px solid {accent_end};
            }}
            #OutlineButton, #SecondaryButton, #PrimaryButton, #OverflowButton {{
                border-radius: 8px;
                min-height: 32px;
                padding: 0 14px;
                font-size: 12px;
                font-weight: 600;
            }}
            #OutlineButton {{
                color: {colors["textSecondary"]};
                background: transparent;
                border: 1px solid #4B4B5B;
            }}
            #OutlineButton:hover {{
                color: {colors["text"]};
                border-color: {colors["accent"]};
            }}
            #SecondaryButton {{
                color: {colors["text"]};
                background: #292932;
                border: 1px solid #343440;
            }}
            #SecondaryButton:hover {{
                background: #32323D;
            }}
            #PrimaryButton {{
                color: white;
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 {colors["accent"]},
                    stop:1 {accent_end}
                );
                border: none;
            }}
            #OverflowButton {{
                color: {colors["textSecondary"]};
                background: transparent;
                border: none;
                min-width: 32px;
                padding: 0;
                font-size: 13px;
            }}
            #OverflowButton:hover {{
                color: {colors["text"]};
                background: #292932;
            }}
            QToolTip {{
                color: {colors["text"]};
                background: {colors["primary"]};
                border: 1px solid {colors["border"]};
            }}
            QScrollBar:vertical {{
                width: 8px;
                background: transparent;
            }}
            QScrollBar::handle:vertical {{
                background: #34343F;
                border-radius: 4px;
            }}
            #EmptyState {{
                color: {colors["textSecondary"]};
                font-size: 13px;
            }}
            #SettingsScroll {{
                background: transparent;
                border: none;
            }}
            #SettingsCard {{
                background: {colors["primary"]};
                border: 1px solid {colors["border"]};
                border-radius: 10px;
            }}
            #SettingsCardTitle {{
                color: {colors["text"]};
                font-size: 15px;
                font-weight: 700;
            }}
            #SettingsCardSubtitle {{
                color: {colors["textSecondary"]};
                font-size: 11px;
            }}
            #SettingsSaveStatus {{
                color: {colors["success"]};
                font-size: 12px;
                font-weight: 600;
            }}
            #SegmentButton {{
                color: {colors["textSecondary"]};
                background: #191920;
                border: 1px solid {colors["border"]};
                border-radius: 7px;
                padding: 7px 16px;
            }}
            #SegmentButton:checked {{
                color: {colors["text"]};
                background: #26323A;
                border-color: {colors["accent"]};
            }}
            #AccentSwatch {{
                border: 2px solid transparent;
                border-radius: 13px;
            }}
            #AccentSwatch:checked {{
                border: 2px solid {colors["text"]};
            }}
            #PathField, QComboBox, QSpinBox {{
                color: {colors["text"]};
                background: #15151B;
                border: 1px solid {colors["border"]};
                border-radius: 7px;
                padding: 6px 9px;
                min-height: 24px;
            }}
            #PathField:focus, QComboBox:focus, QSpinBox:focus {{
                border-color: {colors["accent"]};
            }}
            #Switch {{
                color: {colors["textSecondary"]};
                spacing: 8px;
            }}
            #Switch::indicator {{
                width: 34px;
                height: 18px;
                border-radius: 9px;
                background: #34343F;
                border: 1px solid #454552;
            }}
            #Switch::indicator:checked {{
                background: {colors["accent"]};
                border-color: {colors["accent"]};
            }}
            QFormLayout, QLabel {{
                color: {colors["textSecondary"]};
            }}
            QMenu {{
                color: {colors["text"]};
                background: {colors["primary"]};
                border: 1px solid {colors["border"]};
                padding: 5px;
            }}
            QMenu::item {{
                padding: 7px 18px;
                border-radius: 5px;
            }}
            QMenu::item:selected {{
                background: #2A2A36;
            }}
            """
        )
