"""Validation for remote AVDeck update manifests."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from jsonschema import Draft7Validator, FormatChecker

from ..utils.path_resolver import get_resolver


class UpdateManifestError(ValueError):
    """Raised when update metadata is malformed or unsafe."""


@dataclass(frozen=True)
class UpdateManifest:
    """Validated metadata describing one available app update."""

    app_id: str
    latest_version: str
    package_url: str
    sha256: str
    package_bytes: int
    release_notes_url: str
    released_at: str
    minimum_hub_version: str | None = None

    @classmethod
    def from_mapping(cls, manifest: Mapping[str, Any]) -> "UpdateManifest":
        return cls(
            app_id=str(manifest["appId"]),
            latest_version=str(manifest["latestVersion"]),
            package_url=str(manifest["packageUrl"]),
            sha256=str(manifest["sha256"]),
            package_bytes=int(manifest["packageBytes"]),
            release_notes_url=str(manifest["releaseNotesUrl"]),
            released_at=str(manifest["releasedAt"]),
            minimum_hub_version=(
                str(manifest["minimumHubVersion"])
                if manifest.get("minimumHubVersion")
                else None
            ),
        )


def _load_schema() -> dict[str, Any]:
    schema_path = (
        Path(get_resolver().get_path("config_schema"))
        / "update_manifest_schema.json"
    )
    try:
        with schema_path.open(encoding="utf-8-sig") as schema_file:
            return json.load(schema_file)
    except (OSError, json.JSONDecodeError) as exc:
        raise UpdateManifestError(
            f"Could not load the update manifest schema: {exc}"
        ) from exc


def validate_update_manifest(
    raw_manifest: str | bytes | Mapping[str, Any],
    expected_app_id: str | None = None,
) -> UpdateManifest:
    """Validate remote update JSON without downloading its package."""
    if isinstance(raw_manifest, bytes):
        try:
            raw_manifest = raw_manifest.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise UpdateManifestError(
                "Update manifest is not valid UTF-8"
            ) from exc

    if isinstance(raw_manifest, str):
        try:
            manifest = json.loads(raw_manifest)
        except json.JSONDecodeError as exc:
            raise UpdateManifestError(
                f"Update manifest is not valid JSON: {exc.msg}"
            ) from exc
    elif isinstance(raw_manifest, Mapping):
        manifest = dict(raw_manifest)
    else:
        raise UpdateManifestError("Update manifest must be JSON or a mapping")

    errors = sorted(
        Draft7Validator(
            _load_schema(), format_checker=FormatChecker()
        ).iter_errors(manifest),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        location = ".".join(str(part) for part in errors[0].absolute_path)
        suffix = f" at {location}" if location else ""
        raise UpdateManifestError(
            f"Invalid update manifest{suffix}: {errors[0].message}"
        )

    if expected_app_id and manifest["appId"] != expected_app_id:
        raise UpdateManifestError(
            f"Update manifest is for {manifest['appId']!r}, expected "
            f"{expected_app_id!r}"
        )

    return UpdateManifest.from_mapping(manifest)
