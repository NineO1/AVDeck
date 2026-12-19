"""In-shell Hub Settings canvas matching the AVDeck client design."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..theme_manager import apply_theme_mode
from ...core.secret_store import SecretStore, SecretStoreError
from ...core.ai_service import AIService
from ...utils.path_resolver import get_resolver


ACCENT_PAIRS = (
    ("#22D3EE", "#A855F7"),
    ("#60A5FA", "#22D3EE"),
    ("#A855F7", "#EC4899"),
    ("#10B981", "#22D3EE"),
    ("#F59E0B", "#EF4444"),
)


class SettingsPanel(QWidget):
    """Edit Hub-owned appearance, performance, paths, and update sources."""

    def __init__(
        self,
        parent: QWidget | None,
        config_manager: Any,
        theme_manager: Any,
        on_saved: Callable[[dict[str, Any], dict[str, Any]], None]
        | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("MainCanvas")
        self.config_manager = config_manager
        self.theme_manager = theme_manager
        self.on_saved = on_saved
        self.original_hub = deepcopy(config_manager.load_config("hub"))
        self.original_theme = theme_manager.theme
        self.original_updates = deepcopy(
            config_manager.load_config("updates")
        )
        self.original_ai = deepcopy(config_manager.load_config("ai"))
        self.catalog = config_manager.load_config("catalog")["apps"]
        self.resolver = get_resolver()

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 20)
        root.setSpacing(14)

        title = QLabel("Settings", self)
        title.setObjectName("PageTitle")
        root.addWidget(title)

        scroll = QScrollArea(self)
        scroll.setObjectName("SettingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        contents = QWidget(scroll)
        cards = QVBoxLayout(contents)
        cards.setContentsMargins(0, 0, 0, 0)
        cards.setSpacing(14)

        cards.addWidget(self._customization_card())
        cards.addWidget(self._performance_card())
        cards.addWidget(self._install_paths_card())
        cards.addWidget(self._updates_card())
        cards.addWidget(self._ai_card())
        cards.addStretch(1)
        scroll.setWidget(contents)
        root.addWidget(scroll, 1)

        actions = QHBoxLayout()
        self.save_status = QLabel("", self)
        self.save_status.setObjectName("SettingsSaveStatus")
        actions.addWidget(self.save_status)
        actions.addStretch(1)
        cancel = QPushButton("Cancel", self)
        cancel.setObjectName("SecondaryButton")
        cancel.clicked.connect(self._reset)
        save = QPushButton("Save changes", self)
        save.setObjectName("PrimaryButton")
        save.clicked.connect(self._save)
        actions.addWidget(cancel)
        actions.addWidget(save)
        root.addLayout(actions)

    def _card(self, title: str, subtitle: str = "") -> tuple[QFrame, QVBoxLayout]:
        card = QFrame(self)
        card.setObjectName("SettingsCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(14)
        title_label = QLabel(title, card)
        title_label.setObjectName("SettingsCardTitle")
        layout.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle, card)
            subtitle_label.setObjectName("SettingsCardSubtitle")
            layout.addWidget(subtitle_label)
        return card, layout

    def _customization_card(self) -> QFrame:
        card, layout = self._card("Customization")
        form = QFormLayout()
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(14)

        self.theme_buttons = QButtonGroup(card)
        theme_row = QHBoxLayout()
        theme_row.setSpacing(8)
        selected_mode = self.original_hub["hub"]["theme"]
        for name in ("dark", "light", "system"):
            button = QPushButton(name.title(), card)
            button.setObjectName("SegmentButton")
            button.setCheckable(True)
            button.setProperty("value", name)
            button.setChecked(name == selected_mode)
            self.theme_buttons.addButton(button)
            theme_row.addWidget(button)
        theme_row.addStretch(1)
        form.addRow("Theme", theme_row)

        accent_row = QHBoxLayout()
        accent_row.setSpacing(8)
        self.accent_buttons = QButtonGroup(card)
        selected_accent = (
            self.original_theme["colors"].get("accent", "#22D3EE")
        )
        for index, (accent, end) in enumerate(ACCENT_PAIRS):
            button = QPushButton(card)
            button.setObjectName("AccentSwatch")
            button.setFixedSize(26, 26)
            button.setCheckable(True)
            button.setStyleSheet(
                f"background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
                f"stop:0 {accent},stop:1 {end});"
            )
            button.setProperty("accent", accent)
            button.setProperty("accentEnd", end)
            button.setChecked(accent.lower() == selected_accent.lower())
            self.accent_buttons.addButton(button, index)
            accent_row.addWidget(button)
        accent_row.addStretch(1)
        form.addRow("Accent Color", accent_row)

        self.compact_view = QCheckBox(card)
        self.compact_view.setObjectName("Switch")
        self.compact_view.setChecked(
            self.original_theme["layout"]["appRowHeight"] <= 76
        )
        form.addRow("Compact View", self.compact_view)
        layout.addLayout(form)
        return card

    def _performance_card(self) -> QFrame:
        card, layout = self._card("Performance")
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        performance = self.original_hub["performance"]

        self.performance_mode = QComboBox(card)
        self.performance_mode.addItems(
            ["performance", "balanced", "quality"]
        )
        self.performance_mode.setCurrentText(
            self.original_hub["hub"]["performanceMode"]
        )
        grid.addWidget(QLabel("Performance Mode", card), 0, 0)
        grid.addWidget(self.performance_mode, 0, 1)

        self.max_apps = QSpinBox(card)
        self.max_apps.setRange(1, 5)
        self.max_apps.setValue(performance["maxConcurrentApps"])
        grid.addWidget(QLabel("Max Concurrent Apps", card), 0, 2)
        grid.addWidget(self.max_apps, 0, 3)

        self.cache_cleanup = QSpinBox(card)
        self.cache_cleanup.setRange(1, 168)
        self.cache_cleanup.setSuffix(" hours")
        self.cache_cleanup.setValue(
            performance["cacheCleanupIntervalHours"]
        )
        grid.addWidget(QLabel("Cache Cleanup", card), 1, 0)
        grid.addWidget(self.cache_cleanup, 1, 1)

        self.log_retention = QSpinBox(card)
        self.log_retention.setRange(1, 365)
        self.log_retention.setSuffix(" days")
        self.log_retention.setValue(performance["logRetentionDays"])
        grid.addWidget(QLabel("Log Retention", card), 1, 2)
        grid.addWidget(self.log_retention, 1, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        layout.addLayout(grid)
        return card

    def _install_paths_card(self) -> QFrame:
        card, layout = self._card(
            "App Install Paths",
            "These paths determine where each independent app is installed.",
        )
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        configured = self.original_hub["apps"].get("installPaths", {})
        self.path_fields: dict[str, QLineEdit] = {}
        for app in self.catalog:
            app_id = app["appId"]
            row = QHBoxLayout()
            field = QLineEdit(
                configured.get(app_id, f"apps/{app_id}"), card
            )
            field.setObjectName("PathField")
            browse = QPushButton("Browse", card)
            browse.setObjectName("SecondaryButton")
            browse.clicked.connect(
                lambda _checked=False, target=field: self._browse_path(
                    target
                )
            )
            row.addWidget(field, 1)
            row.addWidget(browse)
            form.addRow(app["name"], row)
            self.path_fields[app_id] = field
        layout.addLayout(form)
        return card

    def _updates_card(self) -> QFrame:
        card, layout = self._card(
            "Online Updates",
            "Downloads remain disabled until each trusted source is enabled.",
        )
        self.updates_enabled = QCheckBox(
            "Enable online app update checks", card
        )
        self.updates_enabled.setObjectName("Switch")
        self.updates_enabled.setChecked(self.original_updates["enabled"])
        layout.addWidget(self.updates_enabled)

        self.update_fields: dict[
            str, tuple[QCheckBox, QComboBox, QLineEdit]
        ] = {}
        for app_id, source in sorted(
            self.original_updates["apps"].items()
        ):
            row = QHBoxLayout()
            enabled = QCheckBox(app_id, card)
            enabled.setObjectName("Switch")
            enabled.setChecked(source["enabled"])
            provider = QComboBox(card)
            provider.addItems(["github-releases", "https"])
            provider.setCurrentText(source["provider"])
            provider.setMaximumWidth(130)
            url = QLineEdit(source["manifestUrl"], card)
            url.setObjectName("PathField")
            row.addWidget(enabled)
            row.addWidget(provider)
            row.addWidget(url, 1)
            layout.addLayout(row)
            self.update_fields[app_id] = (enabled, provider, url)
        return card

    def _ai_card(self) -> QFrame:
        card, layout = self._card(
            "AI Assistance",
            (
                "Optional local Ollama or an OpenAI-compatible API. "
                "Applications never receive stored API keys."
            ),
        )
        self.ai_enabled = QCheckBox("Enable shared AI assistance", card)
        self.ai_enabled.setObjectName("Switch")
        self.ai_enabled.setChecked(self.original_ai["enabled"])
        layout.addWidget(self.ai_enabled)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        self.ai_provider = QComboBox(card)
        self.ai_provider.addItems(["ollama", "openai-compatible"])
        self.ai_provider.setCurrentText(self.original_ai["provider"])
        self.ai_endpoint = QLineEdit(self.original_ai["endpoint"], card)
        self.ai_model = QLineEdit(self.original_ai["model"], card)
        self.ai_api_key = QLineEdit(card)
        self.ai_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ai_api_key.setPlaceholderText(
            "Enter a replacement key; leave blank to keep the stored key"
        )
        grid.addWidget(QLabel("Provider", card), 0, 0)
        grid.addWidget(self.ai_provider, 0, 1)
        grid.addWidget(QLabel("Endpoint", card), 0, 2)
        grid.addWidget(self.ai_endpoint, 0, 3)
        grid.addWidget(QLabel("Default Model", card), 1, 0)
        grid.addWidget(self.ai_model, 1, 1)
        grid.addWidget(QLabel("API Key", card), 1, 2)
        grid.addWidget(self.ai_api_key, 1, 3)

        performance = self.original_ai["performance"]
        self.ai_profile = QComboBox(card)
        self.ai_profile.addItems(["efficient", "balanced", "quality"])
        self.ai_profile.setCurrentText(performance["profile"])
        self.ai_max_requests = QSpinBox(card)
        self.ai_max_requests.setRange(1, 5)
        self.ai_max_requests.setValue(
            performance["maxConcurrentRequests"]
        )
        self.ai_timeout = QSpinBox(card)
        self.ai_timeout.setRange(15, 600)
        self.ai_timeout.setSuffix(" seconds")
        self.ai_timeout.setValue(performance["timeoutSeconds"])
        grid.addWidget(QLabel("AI Performance", card), 2, 0)
        grid.addWidget(self.ai_profile, 2, 1)
        grid.addWidget(QLabel("Concurrent Requests", card), 2, 2)
        grid.addWidget(self.ai_max_requests, 2, 3)
        grid.addWidget(QLabel("Request Timeout", card), 3, 0)
        grid.addWidget(self.ai_timeout, 3, 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 2)
        layout.addLayout(grid)
        self.ai_test_button = QPushButton("Test AI connection", card)
        self.ai_test_button.setObjectName("SecondaryButton")
        self.ai_test_button.clicked.connect(self._test_ai_connection)
        layout.addWidget(self.ai_test_button)
        clear_key = QPushButton("Clear stored API key", card)
        clear_key.setObjectName("SecondaryButton")
        clear_key.clicked.connect(self._clear_ai_key)
        layout.addWidget(clear_key)
        return card

    def _clear_ai_key(self) -> None:
        try:
            SecretStore().delete(self.original_ai["apiKeyName"])
        except SecretStoreError as exc:
            QMessageBox.warning(
                self, "API key not cleared", str(exc)
            )
            return
        self.ai_api_key.clear()
        self.save_status.setText("Stored API key cleared")

    def _test_ai_connection(self) -> None:
        self.ai_test_button.setEnabled(False)
        try:
            status = AIService().status()
        except Exception as exc:
            QMessageBox.warning(
                self, "AI connection failed", str(exc)
            )
            return
        finally:
            self.ai_test_button.setEnabled(True)
        if not status["enabled"]:
            message = "AI assistance is disabled. Save it enabled, then test again."
        elif status["available"]:
            models = ", ".join(status.get("availableModels", [])) or status["model"]
            message = f"AI provider is ready.\nAvailable models: {models}"
        else:
            message = (
                f"AI provider or model {status['model']!r} is unavailable. "
                "Start Ollama and confirm the model name."
            )
        QMessageBox.information(self, "AI connection", message)

    def _browse_path(self, field: QLineEdit) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "Choose app install folder",
            field.text(),
        )
        if not selected:
            return
        selected_path = Path(selected).resolve()
        base = Path(self.resolver.get_base_path()).resolve()
        try:
            selected = selected_path.relative_to(base).as_posix()
        except ValueError:
            selected = str(selected_path)
        field.setText(selected)

    def _pending_values(
        self,
    ) -> tuple[
        dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]
    ]:
        hub = deepcopy(self.original_hub)
        theme = deepcopy(self.original_theme)
        updates = deepcopy(self.original_updates)
        ai = deepcopy(self.original_ai)

        selected_theme = self.theme_buttons.checkedButton()
        theme_mode = (
            selected_theme.property("value")
            if selected_theme is not None
            else "dark"
        )
        hub["hub"]["theme"] = theme_mode
        hub["hub"]["performanceMode"] = (
            self.performance_mode.currentText()
        )
        hub["performance"]["maxConcurrentApps"] = self.max_apps.value()
        hub["performance"][
            "cacheCleanupIntervalHours"
        ] = self.cache_cleanup.value()
        hub["performance"]["logRetentionDays"] = self.log_retention.value()
        hub["apps"].setdefault("installPaths", {})
        for app_id, field in self.path_fields.items():
            hub["apps"]["installPaths"][app_id] = field.text().strip()

        theme = apply_theme_mode(theme, theme_mode)
        selected_accent = self.accent_buttons.checkedButton()
        if selected_accent is not None:
            theme["colors"]["accent"] = selected_accent.property("accent")
            theme["colors"]["accentEnd"] = selected_accent.property(
                "accentEnd"
            )
        theme["layout"]["appRowHeight"] = (
            76 if self.compact_view.isChecked() else 84
        )
        theme["layout"]["appCardLayout"] = "list"
        theme["layout"]["appCardColumns"] = 1

        updates["enabled"] = self.updates_enabled.isChecked()
        for app_id, (enabled, provider, url) in self.update_fields.items():
            updates["apps"][app_id]["enabled"] = enabled.isChecked()
            updates["apps"][app_id]["provider"] = provider.currentText()
            updates["apps"][app_id]["manifestUrl"] = url.text().strip()
        ai["enabled"] = self.ai_enabled.isChecked()
        ai["provider"] = self.ai_provider.currentText()
        ai["endpoint"] = self.ai_endpoint.text().strip().rstrip("/")
        ai["model"] = self.ai_model.text().strip()
        ai["performance"]["profile"] = self.ai_profile.currentText()
        ai["performance"]["maxConcurrentRequests"] = (
            self.ai_max_requests.value()
        )
        ai["performance"]["timeoutSeconds"] = self.ai_timeout.value()
        ai["tasks"].get("captiona", {})["model"] = ai["model"]
        ai["tasks"].get("general", {})["model"] = ai["model"]
        return hub, theme, updates, ai

    def _save(self) -> None:
        hub, theme, updates, ai = self._pending_values()
        validations = (
            self.config_manager.validate_config(hub, "hub"),
            self.config_manager.validate_config(theme, "theme"),
            self.config_manager.validate_config(updates, "updates"),
            self.config_manager.validate_config(ai, "ai"),
        )
        if not all(validations):
            QMessageBox.warning(
                self,
                "Invalid settings",
                "One or more values are invalid. Correct them before saving.",
            )
            return

        saved: list[str] = []
        try:
            api_key = self.ai_api_key.text().strip()
            if api_key:
                SecretStore().set(ai["apiKeyName"], api_key)
            for name, value in (
                ("hub", hub),
                ("updates", updates),
                ("theme", theme),
                ("ai", ai),
            ):
                if not self.config_manager.save_config(name, value):
                    raise OSError(f"Could not save {name} settings")
                saved.append(name)
            self.theme_manager.reload()
        except OSError as exc:
            for name in saved:
                original = {
                    "hub": self.original_hub,
                    "updates": self.original_updates,
                    "theme": self.original_theme,
                    "ai": self.original_ai,
                }[name]
                self.config_manager.save_config(name, original)
            self.theme_manager.reload()
            QMessageBox.warning(
                self, "Settings not saved", str(exc)
            )
            return
        except SecretStoreError as exc:
            QMessageBox.warning(
                self,
                "API key not saved",
                f"The API key could not be protected locally: {exc}",
            )
            return

        self.original_hub = deepcopy(hub)
        self.original_theme = self.theme_manager.theme
        self.original_updates = deepcopy(updates)
        self.original_ai = deepcopy(ai)
        self.ai_api_key.clear()
        if self.on_saved is not None:
            self.on_saved(hub, self.theme_manager.theme)
        self.save_status.setText("Settings saved")

    def _reset(self) -> None:
        """Restore controls to the most recently saved Hub values."""
        self.save_status.clear()
        for button in self.theme_buttons.buttons():
            button.setChecked(
                button.property("value")
                == self.original_hub["hub"]["theme"]
            )
        for button in self.accent_buttons.buttons():
            button.setChecked(
                button.property("accent").lower()
                == self.original_theme["colors"]["accent"].lower()
            )
        self.compact_view.setChecked(
            self.original_theme["layout"]["appRowHeight"] <= 76
        )
        self.performance_mode.setCurrentText(
            self.original_hub["hub"]["performanceMode"]
        )
        self.max_apps.setValue(
            self.original_hub["performance"]["maxConcurrentApps"]
        )
        self.cache_cleanup.setValue(
            self.original_hub["performance"][
                "cacheCleanupIntervalHours"
            ]
        )
        self.log_retention.setValue(
            self.original_hub["performance"]["logRetentionDays"]
        )
        for app_id, field in self.path_fields.items():
            field.setText(
                self.original_hub["apps"]
                .get("installPaths", {})
                .get(app_id, f"apps/{app_id}")
            )
        self.updates_enabled.setChecked(self.original_updates["enabled"])
        for app_id, (enabled, provider, url) in self.update_fields.items():
            source = self.original_updates["apps"][app_id]
            enabled.setChecked(source["enabled"])
            provider.setCurrentText(source["provider"])
            url.setText(source["manifestUrl"])
        self.ai_enabled.setChecked(self.original_ai["enabled"])
        self.ai_provider.setCurrentText(self.original_ai["provider"])
        self.ai_endpoint.setText(self.original_ai["endpoint"])
        self.ai_model.setText(self.original_ai["model"])
        self.ai_profile.setCurrentText(
            self.original_ai["performance"]["profile"]
        )
        self.ai_max_requests.setValue(
            self.original_ai["performance"]["maxConcurrentRequests"]
        )
        self.ai_timeout.setValue(
            self.original_ai["performance"]["timeoutSeconds"]
        )
        self.ai_api_key.clear()
