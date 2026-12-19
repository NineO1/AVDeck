import os
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from PyQt6.QtWidgets import QApplication

from src.ui.components.settings_panel import SettingsPanel
from src.ui.theme_manager import DEFAULT_THEME


class ConfigStub:
    def __init__(self) -> None:
        self.hub = {
            "version": "1.0.0",
            "hub": {
                "name": "AVDeck",
                "theme": "dark",
                "language": "en",
                "performanceMode": "balanced",
            },
            "ui": {
                "windowWidth": 1060,
                "windowHeight": 660,
                "appCardSize": "medium",
                "showConsole": False,
            },
            "paths": {
                "projectsDir": "shared/data/projects",
                "cacheDir": "shared/data/cache",
                "exportsDir": "shared/data/exports",
                "logsDir": "shared/data/logs",
            },
            "performance": {
                "maxConcurrentApps": 2,
                "cacheCleanupIntervalHours": 24,
                "logRetentionDays": 30,
            },
            "apps": {
                "autoUpdate": False,
                "installDir": "apps",
                "installPaths": {
                    "captiona": "apps/captiona",
                },
            },
        }
        self.updates = {
            "version": "1.0.0",
            "enabled": False,
            "defaults": {
                "timeoutSeconds": 30,
                "maxPackageBytes": 536870912,
            },
            "apps": {
                "captiona": {
                    "enabled": False,
                    "provider": "https",
                    "manifestUrl": "https://example.com/latest.json",
                }
            },
        }
        self.saved: list[tuple[str, dict]] = []
        self.ai = {
            "version": "1.0.0",
            "enabled": False,
            "provider": "ollama",
            "endpoint": "http://127.0.0.1:11434",
            "model": "qwen3:8b",
            "apiKeyName": "ai-provider",
            "broker": {"host": "127.0.0.1", "port": 43001},
            "performance": {
                "profile": "balanced",
                "maxConcurrentRequests": 1,
                "timeoutSeconds": 180,
                "keepAlive": "0",
            },
            "tasks": {
                "captiona": {
                    "model": "qwen3:8b",
                    "allowedOperations": ["polish-srt", "translate"],
                },
                "general": {
                    "model": "qwen3:8b",
                    "allowedOperations": ["explain-error", "suggest"],
                },
            },
        }
        self.catalog = {
            "version": "1.0.0",
            "apps": [
                {
                    "appId": "captiona",
                    "name": "Captiona",
                    "subtitle": "Subtitle & Translator",
                    "category": "Audio-to-Text",
                    "icon": "Captiona-ico.ico",
                }
            ],
        }

    def load_config(self, name: str) -> dict:
        if name == "hub":
            return deepcopy(self.hub)
        if name == "catalog":
            return deepcopy(self.catalog)
        if name == "ai":
            return deepcopy(self.ai)
        return deepcopy(self.updates)

    def validate_config(self, value: dict, name: str) -> bool:
        return bool(value)

    def save_config(self, name: str, value: dict) -> bool:
        self.saved.append((name, deepcopy(value)))
        return True


class SettingsPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def test_save_collects_hub_theme_and_updates_only(self) -> None:
        config = ConfigStub()
        theme = Mock()
        theme.theme = deepcopy(DEFAULT_THEME)
        theme.reload.return_value = deepcopy(DEFAULT_THEME)
        theme.theme = deepcopy(DEFAULT_THEME)
        callback = Mock()
        panel = SettingsPanel(None, config, theme, callback)
        panel.compact_view.setChecked(True)
        panel.max_apps.setValue(4)
        panel.path_fields["captiona"].setText("D:/AVDeck Apps/Captiona")
        panel.updates_enabled.setChecked(True)

        panel._save()

        self.assertEqual(
            [name for name, _ in config.saved],
            ["hub", "updates", "theme", "ai"],
        )
        saved_theme = dict(config.saved[2][1])
        self.assertEqual(
            saved_theme["layout"]["appRowHeight"], 76
        )
        saved_hub = dict(config.saved[0][1])
        self.assertEqual(
            saved_hub["apps"]["installPaths"]["captiona"],
            "D:/AVDeck Apps/Captiona",
        )
        callback.assert_called_once()


if __name__ == "__main__":
    unittest.main()
