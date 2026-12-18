import sys
import unittest
from pathlib import Path
from unittest.mock import patch


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from tools import build_avdeck


class BuildAvdeckTests(unittest.TestCase):
    def test_portable_layout_is_assembled_after_pyinstaller(self) -> None:
        with (
            patch.object(build_avdeck, "PROJECT_ROOT", Path("I:/fixture")),
            patch.object(build_avdeck, "HUB_ROOT", Path("I:/fixture/hub")),
            patch.object(
                build_avdeck, "DIST_ROOT", Path("I:/fixture/build/dist")
            ),
            patch.object(
                build_avdeck, "BUILD_ROOT", Path("I:/fixture/build/temp")
            ),
            patch.object(
                build_avdeck, "SPEC_ROOT", Path("I:/fixture/build/spec")
            ),
            patch.object(build_avdeck, "subprocess") as subprocess_module,
            patch.object(build_avdeck, "_copy_runtime_tree") as copy_tree,
            patch.object(build_avdeck.shutil, "copy2"),
            patch.object(build_avdeck.shutil, "rmtree"),
            patch.object(Path, "exists", return_value=True),
            patch.object(Path, "mkdir"),
            patch.object(Path, "resolve", side_effect=lambda self: self),
        ):
            output = build_avdeck.build()

        self.assertEqual(output, Path("I:/fixture/build/dist/AVDeck"))
        subprocess_module.run.assert_called_once()
        self.assertEqual(copy_tree.call_count, 3)


if __name__ == "__main__":
    unittest.main()
