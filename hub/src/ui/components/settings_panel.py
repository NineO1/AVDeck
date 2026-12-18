"""Validated Hub-only settings dialog for AVDeck."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


class SettingsPanel(QDialog):
    """Edit Hub appearance, performance, and update configuration."""

    def __init__(
        self,
        parent: QWidget | None,
        config_manager: Any,
        theme_manager: Any,
        on_saved: Callable[[dict[str, Any], dict[str, Any]], None]
        | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("AVDeck Settings")
        self.resize(720, 620)
        self.setModal(True)

        self.config_manager = config_manager
        self.theme_manager = theme_manager
        self.on_saved = on_saved
        self.original_hub = deepcopy(config_manager.load_config("hub"))
        self.original_theme = theme_manager.theme
        self.original_updates = deepcopy(
            config_manager.load_config("updates")
        )

        root = QVBoxLayout(self)
        tabs = QTabWidget(self)
        tabs.addTab(self._appearance_tab(), "Appearance")
        tabs.addTab(self._performance_tab(), "Performance")
        tabs.addTab(self._updates_tab(), "Updates")
        root.addWidget(tabs)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            self,
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _appearance_tab(self) -> QWidget:
        tab = QWidget(self)
        layout = QFormLayout(tab)
        layout.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow
        )

        layout.addRow(QLabel("These settings affect AVDeck and shared app shells."))
        self.color_fields: dict[str, QLineEdit] = {}
        for key in (
            "primary",
            "secondary",
            "accent",
            "text",
            "textSecondary",
            "background",
            "border",
        ):
            field = QLineEdit(self.original_theme["colors"][key], tab)
            self.color_fields[key] = field
            layout.addRow(key, field)

        self.font_family = QLineEdit(
            self.original_theme["typography"]["fontFamily"], tab
        )
        layout.addRow("Font family", self.font_family)

        self.font_size = QSpinBox(tab)
        self.font_size.setRange(8, 32)
        self.font_size.setValue(
            self.original_theme["typography"]["fontSize"]["default"]
        )
        layout.addRow("Default font size", self.font_size)

        self.card_layout = QComboBox(tab)
        self.card_layout.addItems(["grid", "list"])
        self.card_layout.setCurrentText(
            self.original_theme["layout"]["appCardLayout"]
        )
        layout.addRow("App card layout", self.card_layout)

        self.card_columns = QSpinBox(tab)
        self.card_columns.setRange(1, 6)
        self.card_columns.setValue(
            self.original_theme["layout"]["appCardColumns"]
        )
        layout.addRow("Grid columns", self.card_columns)
        return tab

    def _performance_tab(self) -> QWidget:
        tab = QWidget(self)
        layout = QFormLayout(tab)
        performance = self.original_hub["performance"]

        self.performance_mode = QComboBox(tab)
        self.performance_mode.addItems(
            ["performance", "balanced", "quality"]
        )
        self.performance_mode.setCurrentText(
            self.original_hub["hub"]["performanceMode"]
        )
        layout.addRow("Hub performance mode", self.performance_mode)

        self.max_apps = QSpinBox(tab)
        self.max_apps.setRange(1, 10)
        self.max_apps.setValue(performance["maxConcurrentApps"])
        layout.addRow("Maximum concurrent apps", self.max_apps)

        self.cache_cleanup = QSpinBox(tab)
        self.cache_cleanup.setRange(1, 168)
        self.cache_cleanup.setSuffix(" hours")
        self.cache_cleanup.setValue(
            performance["cacheCleanupIntervalHours"]
        )
        layout.addRow("Cache cleanup interval", self.cache_cleanup)

        self.log_retention = QSpinBox(tab)
        self.log_retention.setRange(1, 365)
        self.log_retention.setSuffix(" days")
        self.log_retention.setValue(performance["logRetentionDays"])
        layout.addRow("Log retention", self.log_retention)
        return tab

    def _updates_tab(self) -> QWidget:
        tab = QWidget(self)
        root = QVBoxLayout(tab)

        self.updates_enabled = QCheckBox(
            "Enable online app update checks", tab
        )
        self.updates_enabled.setChecked(self.original_updates["enabled"])
        root.addWidget(self.updates_enabled)

        scroll = QScrollArea(tab)
        scroll.setWidgetResizable(True)
        container = QWidget(scroll)
        container_layout = QVBoxLayout(container)
        self.update_fields: dict[
            str, tuple[QCheckBox, QComboBox, QLineEdit]
        ] = {}

        for app_id, source in sorted(self.original_updates["apps"].items()):
            group = QGroupBox(app_id, container)
            form = QFormLayout(group)

            enabled = QCheckBox("Use this update source", group)
            enabled.setChecked(source["enabled"])
            provider = QComboBox(group)
            provider.addItems(["github-releases", "https"])
            provider.setCurrentText(source["provider"])
            manifest_url = QLineEdit(source["manifestUrl"], group)

            form.addRow(enabled)
            form.addRow("Provider", provider)
            form.addRow("Latest manifest URL", manifest_url)
            container_layout.addWidget(group)
            self.update_fields[app_id] = (
                enabled,
                provider,
                manifest_url,
            )

        container_layout.addStretch(1)
        scroll.setWidget(container)
        root.addWidget(scroll, 1)
        return tab

    def _pending_values(
        self,
    ) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        hub = deepcopy(self.original_hub)
        hub["hub"]["performanceMode"] = self.performance_mode.currentText()
        hub["performance"]["maxConcurrentApps"] = self.max_apps.value()
        hub["performance"][
            "cacheCleanupIntervalHours"
        ] = self.cache_cleanup.value()
        hub["performance"]["logRetentionDays"] = self.log_retention.value()

        theme = deepcopy(self.original_theme)
        for key, field in self.color_fields.items():
            theme["colors"][key] = field.text().strip()
        theme["typography"]["fontFamily"] = self.font_family.text().strip()
        theme["typography"]["fontSize"][
            "default"
        ] = self.font_size.value()
        theme["layout"]["appCardLayout"] = self.card_layout.currentText()
        theme["layout"]["appCardColumns"] = self.card_columns.value()

        updates = deepcopy(self.original_updates)
        updates["enabled"] = self.updates_enabled.isChecked()
        for app_id, (enabled, provider, url) in self.update_fields.items():
            updates["apps"][app_id]["enabled"] = enabled.isChecked()
            updates["apps"][app_id][
                "provider"
            ] = provider.currentText()
            updates["apps"][app_id]["manifestUrl"] = url.text().strip()

        return hub, theme, updates

    def _save(self) -> None:
        hub, theme, updates = self._pending_values()
        validations = (
            self.config_manager.validate_config(hub, "hub"),
            self.config_manager.validate_config(theme, "theme"),
            self.config_manager.validate_config(updates, "updates"),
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
            for name, value in (
                ("hub", hub),
                ("updates", updates),
                ("theme", theme),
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
                }[name]
                self.config_manager.save_config(name, original)
            self.theme_manager.reload()
            QMessageBox.warning(
                self,
                "Settings not saved",
                str(exc),
            )
            return

        if self.on_saved is not None:
            self.on_saved(hub, self.theme_manager.theme)
        self.accept()