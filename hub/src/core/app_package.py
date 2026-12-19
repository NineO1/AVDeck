"""Safe validation of AVDeck application package ZIP files."""

from __future__ import annotations

import hashlib
import json
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from jsonschema import Draft7Validator

from ..utils.path_resolver import get_resolver


MANIFEST_NAME = "manifest.json"
MAX_TOTAL_UNCOMPRESSED_SIZE = 2 * 1024 * 1024 * 1024
MAX_FILE_UNCOMPRESSED_SIZE = 512 * 1024 * 1024


class AppPackageError(ValueError):
    """Raised when an AVDeck app package is invalid or unsafe."""


@dataclass(frozen=True)
class ValidatedAppPackage:
    """A package whose manifest, paths, and file checksums were verified."""

    archive_path: Path
    manifest: dict[str, Any]
    package_files: frozenset[str]


def _safe_member_path(name: str) -> PurePosixPath:
    if "\\" in name or not name or name.endswith("/"):
        raise AppPackageError(f"Unsafe package path: {name!r}")

    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise AppPackageError(f"Unsafe package path: {name!r}")
    return path


def _load_manifest_schema() -> dict[str, Any]:
    schema_path = (
        Path(get_resolver().get_path("config_schema")) / "app_manifest_schema.json"
    )
    try:
        with schema_path.open(encoding="utf-8-sig") as schema_file:
            schema = json.load(schema_file)
    except (OSError, json.JSONDecodeError) as exc:
        raise AppPackageError(
            f"Could not load the app manifest schema: {exc}"
        ) from exc

    return schema


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    return stat.S_IFMT(info.external_attr >> 16) == stat.S_IFLNK


def validate_app_package(package_path: str | Path) -> ValidatedAppPackage:
    """Validate an AVDeck ZIP package without extracting it."""
    archive_path = Path(package_path).resolve()
    if not archive_path.is_file():
        raise AppPackageError(f"Package not found: {archive_path}")

    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            infos = archive.infolist()
            all_names = [info.filename for info in infos]
            if len(all_names) != len(set(all_names)):
                raise AppPackageError("Package contains duplicate file entries")
            names = [info.filename for info in infos if not info.is_dir()]

            if MANIFEST_NAME not in names:
                raise AppPackageError(
                    f"Package is missing required {MANIFEST_NAME!r}"
                )

            total_size = 0
            for info in infos:
                if info.is_dir():
                    _safe_member_path(info.filename.rstrip("/"))
                    continue

                _safe_member_path(info.filename)
                if info.flag_bits & 0x1:
                    raise AppPackageError(
                        f"Encrypted package entries are not supported: {info.filename}"
                    )
                if _is_symlink(info):
                    raise AppPackageError(
                        f"Symbolic links are not allowed: {info.filename}"
                    )
                if info.file_size > MAX_FILE_UNCOMPRESSED_SIZE:
                    raise AppPackageError(
                        f"Package entry is too large: {info.filename}"
                    )
                total_size += info.file_size

            if total_size > MAX_TOTAL_UNCOMPRESSED_SIZE:
                raise AppPackageError("Package exceeds the allowed extracted size")

            try:
                manifest = json.loads(
                    archive.read(MANIFEST_NAME).decode("utf-8-sig")
                )
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise AppPackageError(
                    f"{MANIFEST_NAME} is not valid UTF-8 JSON"
                ) from exc

            errors = sorted(
                Draft7Validator(_load_manifest_schema()).iter_errors(manifest),
                key=lambda error: list(error.absolute_path),
            )
            if errors:
                location = ".".join(str(part) for part in errors[0].absolute_path)
                suffix = f" at {location}" if location else ""
                raise AppPackageError(
                    f"Invalid app manifest{suffix}: {errors[0].message}"
                )

            declared_files = manifest["files"]
            declared_paths = [entry["path"] for entry in declared_files]
            if len(declared_paths) != len(set(declared_paths)):
                raise AppPackageError("Manifest contains duplicate file paths")

            actual_payload_files = set(names) - {MANIFEST_NAME}
            expected_payload_files = set(declared_paths)
            if actual_payload_files != expected_payload_files:
                missing = sorted(expected_payload_files - actual_payload_files)
                undeclared = sorted(actual_payload_files - expected_payload_files)
                details: list[str] = []
                if missing:
                    details.append(f"missing files: {', '.join(missing)}")
                if undeclared:
                    details.append(
                        f"undeclared files: {', '.join(undeclared)}"
                    )
                raise AppPackageError("; ".join(details))

            if manifest["entryPoint"] not in expected_payload_files:
                raise AppPackageError("Manifest entryPoint is not a package file")
            if manifest["configFile"] not in expected_payload_files:
                raise AppPackageError("Manifest configFile is not a package file")

            assets = manifest.get("assets", {})
            for asset_type in ("logo", "icon"):
                asset = assets.get(asset_type)
                if asset and asset not in expected_payload_files:
                    raise AppPackageError(
                        f"Manifest {asset_type} is not a package file"
                    )

            shortcut = manifest.get("shortcut")
            if (
                shortcut
                and shortcut["iconPath"] not in expected_payload_files
            ):
                raise AppPackageError(
                    "Manifest shortcut icon is not a package file"
                )

            for declaration in declared_files:
                checksum = hashlib.sha256(
                    archive.read(declaration["path"])
                ).hexdigest()
                if checksum != declaration["sha256"]:
                    raise AppPackageError(
                        f"Checksum mismatch for {declaration['path']}"
                    )

            return ValidatedAppPackage(
                archive_path=archive_path,
                manifest=manifest,
                package_files=frozenset(expected_payload_files),
            )
    except zipfile.BadZipFile as exc:
        raise AppPackageError(f"Not a valid ZIP package: {archive_path}") from exc


def extract_validated_app_package(
    package: ValidatedAppPackage, destination: str | Path
) -> Path:
    """Extract only the verified payload files into an empty directory."""
    destination_path = Path(destination).resolve()
    destination_path.mkdir(parents=True, exist_ok=True)

    if any(destination_path.iterdir()):
        raise AppPackageError("Package staging directory is not empty")

    try:
        with zipfile.ZipFile(package.archive_path, "r") as archive:
            checksums = {
                entry["path"]: entry["sha256"]
                for entry in package.manifest["files"]
            }
            for member in package.package_files:
                target = destination_path / PurePosixPath(member)
                target.parent.mkdir(parents=True, exist_ok=True)
                checksum = hashlib.sha256()
                with archive.open(member) as source, target.open("wb") as output:
                    while chunk := source.read(64 * 1024):
                        checksum.update(chunk)
                        output.write(chunk)
                if checksum.hexdigest() != checksums[member]:
                    target.unlink(missing_ok=True)
                    raise AppPackageError(
                        f"Package changed during extraction: {member}"
                    )
    except OSError as exc:
        raise AppPackageError(f"Could not stage app package: {exc}") from exc

    return destination_path
