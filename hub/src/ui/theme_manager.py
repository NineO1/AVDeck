"""Validated theme loading and application support for AVDeck."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from ..core.config_manager import get_config_manager
from ..utils.logger import get_logger


logger = get_logger(__name__)


DEFAULT_THEME: dict[str, Any] = {
    "version": "1.0.0",
    "name": "dark_default",
    "colors": {
        "primary": "#1D1D24",
        "secondary": "#16161B",
        "accent": "#22D3EE",
        "accentEnd": "#A855F7",
        "text": "#F5F5F7",
        "textSecondary": "#9CA3AF",
        "success": "#10B981",
        "warning": "#FFB900",
        "error": "#EF4444",
        "background": "#121216",
        "border": "#2A2A35",
    },
    "typography": {
        "fontFamily": "Segoe UI",
        "fontSize": {
            "default": 10,
            "small": 9,
            "header": 14,
            "title": 18,
            "large": 24,
        },
        "fontWeight": {
            "normal": 400,
            "medium": 500,
            "semibold": 600,
            "bold": 700,
        },
    },
    "layout": {
        "appCardLayout": "list",
        "appCardColumns": 1,
        "sidebarWidth": 200,
        "topBarHeight": 48,
        "windowPadding": 24,
        "appRowHeight": 84,
        "appIconSize": 40,
        "searchWidth": 320,
        "spacing": {"xs": 4, "sm": 8, "md": 16, "lg": 24, "xl": 32},
        "radius": {"small": 4, "medium": 8, "large": 12},
    },
    "shadows": {
        "small": "0 1px 3px rgba(0,0,0,0.3)",
        "medium": "0 4px 8px rgba(0,0,0,0.4)",
        "large": "0 8px 16px rgba(0,0,0,0.5)",
    },
}


class ThemeManager:
    """Loads validated Hub theme data and owns reload/save operations."""

    _instance: "ThemeManager | None" = None

    def __new__(cls) -> "ThemeManager":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return
        self._config_manager = get_config_manager()
        self._theme: dict[str, Any] = {}
        self.reload()
        self._initialized = True

    @property
    def theme(self) -> dict[str, Any]:
        """Return a defensive copy for UI consumers."""
        return deepcopy(self._theme)

    def reload(self) -> dict[str, Any]:
        """Reload and validate theme.json, falling back safely if invalid."""
        hub_config = self._config_manager.load_config("hub")
        requested_theme = hub_config.get("hub", {}).get("theme", "dark")
        loaded = self._config_manager.load_config("theme")

        if self._config_manager.validate_config(loaded, "theme"):
            self._theme = deepcopy(loaded)
            logger.info("Loaded theme %s", self._theme["name"])
        else:
            self._theme = deepcopy(DEFAULT_THEME)
            logger.warning(
                "Theme %s failed validation; using AVDeck defaults",
                requested_theme,
            )

        return self.theme

    def save(self, theme: dict[str, Any]) -> bool:
        """Validate and persist a replacement Hub theme."""
        if not self._config_manager.validate_config(theme, "theme"):
            logger.warning("Refusing to save invalid theme configuration")
            return False

        if not self._config_manager.save_config("theme", theme):
            return False

        self._theme = deepcopy(theme)
        logger.info("Saved theme %s", theme["name"])
        return True


def get_theme_manager() -> ThemeManager:
    """Return the shared ThemeManager."""
    return ThemeManager()