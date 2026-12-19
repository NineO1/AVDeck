import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.config_manager import get_config_manager


class ConfigManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = get_config_manager()
        self.manager.clear_cache()

    def test_loads_and_validates_hub_and_theme_configs(self) -> None:
        hub_config = self.manager.load_config("hub")
        theme_config = self.manager.load_config("theme")

        self.assertEqual(hub_config["hub"]["name"], "AVDeck")
        self.assertIn("colors", theme_config)
        self.assertIn("typography", theme_config)

    def test_save_and_reload_config_uses_requested_location(self) -> None:
        original = self.manager.load_config("hub")
        updated = json.loads(json.dumps(original))
        updated["ui"]["windowWidth"] = 1400

        with tempfile.TemporaryDirectory() as temp_dir:
            config_path = Path(temp_dir) / "hub.json"
            with patch.object(
                self.manager, "_get_config_path", return_value=config_path
            ):
                self.assertTrue(self.manager.save_config("hub", updated))
                self.manager.clear_cache("hub")
                loaded = self.manager.load_config("hub")

        self.assertEqual(loaded["ui"]["windowWidth"], 1400)

    def test_unknown_config_type_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown config type"):
            self.manager.load_config("unknown")

    def test_loads_update_registry_disabled_by_default(self) -> None:
        update_config = self.manager.load_config("updates")

        self.assertFalse(update_config["enabled"])
        self.assertEqual(
            set(update_config["apps"]),
            {
                "captiona",
                "isola",
                "transcod",
                "siphon",
                "midia",
                "avdeck-demo",
            },
        )
        for source in update_config["apps"].values():
            self.assertFalse(source["enabled"])
            self.assertIn(source["provider"], {"github-releases", "https"})
            self.assertTrue(source["manifestUrl"].startswith("https://"))


if __name__ == "__main__":
    unittest.main()