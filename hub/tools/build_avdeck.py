#!/usr/bin/env python
"""Build the portable Windows AVDeck Hub distribution."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
HUB_ROOT = PROJECT_ROOT / "hub"
DIST_ROOT = PROJECT_ROOT / "build" / "dist"
BUILD_ROOT = PROJECT_ROOT / "build" / "temp"
SPEC_ROOT = PROJECT_ROOT / "build" / "spec"


def _copy_runtime_tree(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination, dirs_exist_ok=True)


def build() -> Path:
    """Build AVDeck.exe and assemble portable writable runtime folders."""
    for required in (
        PROJECT_ROOT / "VERSION",
        HUB_ROOT / "src" / "main.py",
        PROJECT_ROOT
        / "shared"
        / "resources"
        / "assets"
        / "Hub-ico.ico",
    ):
        if not required.exists():
            raise FileNotFoundError(f"Required build input is missing: {required}")

    DIST_ROOT.mkdir(parents=True, exist_ok=True)
    BUILD_ROOT.mkdir(parents=True, exist_ok=True)
    SPEC_ROOT.mkdir(parents=True, exist_ok=True)

    output_root = DIST_ROOT / "AVDeck"
    if output_root.exists():
        shutil.rmtree(output_root)

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        "AVDeck",
        "--icon",
        str(
            PROJECT_ROOT
            / "shared"
            / "resources"
            / "assets"
            / "Hub-ico.ico"
        ),
        "--distpath",
        str(DIST_ROOT),
        "--workpath",
        str(BUILD_ROOT),
        "--specpath",
        str(SPEC_ROOT),
        "--paths",
        str(HUB_ROOT),
        "--collect-all",
        "win32com",
        "--collect-all",
        "pythoncom",
        str(HUB_ROOT / "src" / "main.py"),
    ]
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)

    _copy_runtime_tree(
        HUB_ROOT / "src" / "config",
        output_root / "hub" / "src" / "config",
    )
    _copy_runtime_tree(
        PROJECT_ROOT / "shared" / "resources",
        output_root / "shared" / "resources",
    )
    _copy_runtime_tree(
        PROJECT_ROOT / "shared" / "templates",
        output_root / "shared" / "templates",
    )
    _copy_runtime_tree(
        PROJECT_ROOT / "shared" / "python",
        output_root / "shared" / "python",
    )
    shutil.copy2(PROJECT_ROOT / "VERSION", output_root / "VERSION")

    (output_root / "apps").mkdir(parents=True, exist_ok=True)
    for directory in ("projects", "cache", "exports", "logs", "secrets"):
        (output_root / "shared" / "data" / directory).mkdir(
            parents=True, exist_ok=True
        )

    return output_root


if __name__ == "__main__":
    try:
        distribution = build()
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"AVDeck build failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
    print(distribution)
