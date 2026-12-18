"""Build validated .avdapp packages from independent app folders."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from .app_package import ValidatedAppPackage, validate_app_package
from .config_manager import get_config_manager


class AppPackagerError(ValueError):
    """Raised when an app folder cannot be packaged safely."""


EXCLUDED_DIRECTORIES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "build",
    "dist",
    "cache",
    "logs",
}
EXCLUDED_FILE_NAMES = {
    ".DS_Store",
    "Thumbs.db",
    "desktop.ini",
}
EXCLUDED_FILE_PATTERNS = (
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.pfx",
    "*.p12",
    "*.pyc",
    "*.pyo",
    "*.avdapp",
)


@dataclass(frozen=True)
class BuiltAppPackage:
    """Result of building and validating an AVDeck package."""

    package_path: Path
    validation: ValidatedAppPackage


def _safe_relative_file(root: Path, relative: str, label: str) -> Path:
    if "\\" in relative:
        raise AppPackagerError(
            f"{label} must use portable forward slashes: {relative!r}"
        )
    candidate = (root / PurePosixPath(relative)).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise AppPackagerError(
            f"{label} escapes the app folder: {relative!r}"
        ) from exc
    if not candidate.is_file():
        raise AppPackagerError(f"{label} is missing: {relative}")
    return candidate


def _excluded(path: Path, app_root: Path) -> bool:
    relative = path.relative_to(app_root)
    if any(part in EXCLUDED_DIRECTORIES for part in relative.parts[:-1]):
        return True
    if path.name in EXCLUDED_FILE_NAMES:
        return True
    for pattern in EXCLUDED_FILE_PATTERNS:
        if Path(path.name).match(pattern):
            return True
    return False


def _load_config(app_root: Path) -> dict[str, Any]:
    config_path = app_root / "config.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise AppPackagerError(
            f"App config is missing: {config_path}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise AppPackagerError(f"App config is invalid JSON: {exc.msg}") from exc

    if not isinstance(config, dict):
        raise AppPackagerError("App config must be a JSON object")
    if not get_config_manager().validate_config(config, "app"):
        raise AppPackagerError("App config failed AVDeck schema validation")
    return config


def build_app_package(
    app_folder: str | Path,
    output_folder: str | Path,
) -> BuiltAppPackage:
    """Create and validate one deterministic-shape AVDeck app package."""
    app_root = Path(app_folder).resolve()
    if not app_root.is_dir():
        raise AppPackagerError(f"App folder is missing: {app_root}")

    output_root = Path(output_folder).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    config = _load_config(app_root)
    app_id = config["appId"]
    version = config["version"]
    entry_point = config.get("entryPoint")
    if not isinstance(entry_point, str) or not entry_point:
        raise AppPackagerError("App config requires an entryPoint")
    _safe_relative_file(app_root, entry_point, "App entry point")

    shortcut = config.get("shortcut")
    if shortcut:
        _safe_relative_file(
            app_root, shortcut["iconPath"], "Shortcut icon"
        )
        working_directory = shortcut.get("workingDirectory")
        if working_directory:
            working_path = (app_root / PurePosixPath(working_directory)).resolve()
            try:
                working_path.relative_to(app_root)
            except ValueError as exc:
                raise AppPackagerError(
                    "Shortcut working directory escapes the app folder"
                ) from exc
            if not working_path.is_dir():
                raise AppPackagerError(
                    f"Shortcut working directory is missing: "
                    f"{working_directory}"
                )

    config["installed"] = False
    normalized_config = (
        json.dumps(config, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")

    payload: dict[str, bytes] = {}
    for path in sorted(app_root.rglob("*"), key=lambda item: item.as_posix()):
        if not path.is_file() or _excluded(path, app_root):
            continue
        relative = path.relative_to(app_root).as_posix()
        if relative == "config.json":
            payload[relative] = normalized_config
        else:
            try:
                payload[relative] = path.read_bytes()
            except OSError as exc:
                raise AppPackagerError(
                    f"Could not read package file {relative}: {exc}"
                ) from exc

    if "config.json" not in payload:
        raise AppPackagerError("Normalized config.json was not packaged")

    manifest: dict[str, Any] = {
        "formatVersion": 1,
        "appId": app_id,
        "name": config["name"],
        "version": version,
        "entryPoint": entry_point,
        "configFile": "config.json",
        "files": [
            {
                "path": relative,
                "sha256": hashlib.sha256(content).hexdigest(),
            }
            for relative, content in payload.items()
        ],
    }
    if config.get("description"):
        manifest["description"] = config["description"]
    if config.get("handoff"):
        manifest["handoff"] = config["handoff"]
    if shortcut:
        manifest["shortcut"] = shortcut
        manifest.setdefault("assets", {})["icon"] = shortcut["iconPath"]

    package_path = output_root / f"{app_id}-{version}.avdapp"
    temporary = tempfile.NamedTemporaryFile(
        prefix=f".{app_id}-{version}-",
        suffix=".tmp",
        dir=output_root,
        delete=False,
    )
    temporary_path = Path(temporary.name)
    temporary.close()

    try:
        with zipfile.ZipFile(
            temporary_path, "w", compression=zipfile.ZIP_DEFLATED
        ) as archive:
            archive.writestr(
                "manifest.json",
                json.dumps(manifest, indent=2, ensure_ascii=False),
            )
            for relative, content in payload.items():
                archive.writestr(relative, content)
        os.replace(temporary_path, package_path)
        validation = validate_app_package(package_path)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        package_path.unlink(missing_ok=True)
        raise

    return BuiltAppPackage(package_path, validation)
