import sys
import unittest
from pathlib import Path


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.utils.path_resolver import get_resolver


class PathResolverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.resolver = get_resolver()

    def test_base_and_standard_paths_are_resolved(self) -> None:
        base = Path(self.resolver.get_base_path())

        self.assertTrue((base / "hub").is_dir())
        self.assertTrue((base / "shared").is_dir())
        self.assertEqual(
            Path(self.resolver.get_path("assets")),
            base / "shared" / "resources" / "assets",
        )

    def test_join_path_keeps_result_inside_base(self) -> None:
        joined = self.resolver.join_path("projects", "sample", "audio.wav")

        self.assertTrue(self.resolver.is_inside_base(joined))
        self.assertTrue(joined.endswith(str(Path("sample") / "audio.wav")))

    def test_unknown_path_key_is_explicit(self) -> None:
        with self.assertRaisesRegex(KeyError, "does-not-exist"):
            self.resolver.get_path("does-not-exist")


if __name__ == "__main__":
    unittest.main()
