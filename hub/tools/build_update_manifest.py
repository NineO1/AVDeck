#!/usr/bin/env python
"""Build a validated latest.json from an AVDeck app package."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path


HUB_ROOT = Path(__file__).resolve().parents[1]
if str(HUB_ROOT) not in sys.path:
    sys.path.insert(0, str(HUB_ROOT))

from src.core.update_manifest_builder import (
    UpdateManifestBuildError,
    build_update_manifest,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build an AVDeck GitHub Release update manifest."
    )
    parser.add_argument("package", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repository", default="NineO1/AVDeck")
    parser.add_argument("--release-tag")
    parser.add_argument("--minimum-hub-version")
    parser.add_argument(
        "--released-at",
        help="ISO 8601 release time; defaults to the current UTC time.",
    )
    arguments = parser.parse_args()

    released_at = None
    if arguments.released_at:
        try:
            released_at = datetime.fromisoformat(
                arguments.released_at.replace("Z", "+00:00")
            )
        except ValueError as exc:
            parser.error(f"invalid --released-at: {exc}")

    try:
        built = build_update_manifest(
            arguments.package,
            arguments.output,
            repository=arguments.repository,
            release_tag=arguments.release_tag,
            minimum_hub_version=arguments.minimum_hub_version,
            released_at=released_at,
        )
    except (OSError, ValueError, UpdateManifestBuildError) as exc:
        print(f"Manifest build failed: {exc}", file=sys.stderr)
        return 1

    print(built.path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
