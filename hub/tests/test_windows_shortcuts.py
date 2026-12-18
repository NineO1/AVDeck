import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.windows_shortcuts import (
    ShortcutRecord,
    WindowsShortcutManager,
)


class WindowsShortcutTests(unittest.TestCase):
    def test_creates_start_menu_link_without_desktop_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            app_root = root / "apps" / "sample-app"
            entry_point = app_root / "SampleApp.exe"
            icon = app_root / "assets" / "sample.ico"
            entry_point.parent.mkdir(parents=True)
            icon.parent.mkdir(parents=True)
            entry_point.write_bytes(b"exe")
            icon.write_bytes(b"ico")
            writer = Mock()
            manager = WindowsShortcutManager(
                root / "Start Menu" / "Programs",
                writer,
            )
            app = SimpleNamespace(
                name="Sample App",
                entry_point="SampleApp.exe",
                shortcut={
                    "displayName": "Sample App",
                    "startMenuFolder": "AVDeck",
                    "iconPath": "assets/sample.ico",
                    "arguments": ["--standalone"],
                    "workingDirectory": ".",
                },
            )

            record = manager.create(app, app_root)
            values = writer.call_args.kwargs

            self.assertEqual(
                record.relative_path, "AVDeck/Sample App.lnk"
            )
            self.assertEqual(
                values["link_path"],
                root
                / "Start Menu"
                / "Programs"
                / "AVDeck"
                / "Sample App.lnk",
            )
            self.assertNotIn("Desktop", str(values["link_path"]))

    def test_remove_only_targets_recorded_link_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            manager = WindowsShortcutManager(root)
            link = root / "AVDeck" / "Sample.lnk"
            link.parent.mkdir(parents=True)
            link.write_bytes(b"managed")

            manager.remove(
                ShortcutRecord("AVDeck/Sample.lnk")
            )

            self.assertFalse(link.exists())


if __name__ == "__main__":
    unittest.main()
