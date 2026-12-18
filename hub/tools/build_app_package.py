#!/usr/bin/env python
"""Command-line .avdapp builder for independent AVDeck applications."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


HUB_ROOT = Path(__file__).resolve().parents[1]
if str(HUB_ROOT) not in sys.path:
    sys.path.insert(0, str(HUB_ROOT))

from src.core.app_packager import AppPackagerError, build_app_package


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build and validate an AVDeck .avdapp package."
    )
    parser.add_argument(
        "app_folder",
        type=Path,
        help="Independent app folder containing config.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Folder where the generated .avdapp will be written",
    )
    arguments = parser.parse_args()

    try:
        built = build_app_package(arguments.app_folder, arguments.output)
    except (AppPackagerError, OSError, ValueError) as exc:
        print(f"Package build failed: {exc}", file=sys.stderr)
        return 1

    print(built.package_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
