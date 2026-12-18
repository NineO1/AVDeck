import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.ui.theme_manager import DEFAULT_THEME, ThemeManager


class ThemeManagerTests(unittest.TestCase):
    def tearDown(self) -> None:
        ThemeManager._instance = None

    def test_loads_valid_theme_as_defensive_copy(self) -> None:
        config = Mock()
        config.load_config.side_effect = (
            lambda name: {"hub": {"theme": "dark"}}
            if name == "hub"
            else deepcopy(DEFAULT_THEME)
        )
        config.validate_config.return_value = True

        with patch(
            "src.ui.theme_manager.get_config_manager",
            return_value=config,
        ):
            manager = ThemeManager()
            first = manager.theme
            first["colors"]["accent"] = "#000000"

        self.assertEqual(
            manager.theme["colors"]["accent"],
            DEFAULT_THEME["colors"]["accent"],
        )

    def test_invalid_theme_uses_safe_default(self) -> None:
        config = Mock()
        config.load_config.side_effect = (
            lambda name: {"hub": {"theme": "dark"}}
            if name == "hub"
            else {"name": "broken"}
        )
        config.validate_config.return_value = False

        with patch(
            "src.ui.theme_manager.get_config_manager",
            return_value=config,
        ):
            theme = ThemeManager().theme

        self.assertEqual(theme, DEFAULT_THEME)

    def test_save_rejects_invalid_theme_without_persisting(self) -> None:
        config = Mock()
        config.load_config.side_effect = (
            lambda name: {"hub": {"theme": "dark"}}
            if name == "hub"
            else deepcopy(DEFAULT_THEME)
        )
        config.validate_config.side_effect = [True, False]

        with patch(
            "src.ui.theme_manager.get_config_manager",
            return_value=config,
        ):
            manager = ThemeManager()
            result = manager.save({"name": "broken"})

        self.assertFalse(result)
        config.save_config.assert_not_called()


if __name__ == "__main__":
    unittest.main()
