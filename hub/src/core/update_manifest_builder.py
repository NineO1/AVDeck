"""Build release manifests from validated AVDeck application packages."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .app_package import AppPackageError, validate_app_package
from .update_manifest import UpdateManifest, validate_update_manifest


class UpdateManifestBuildError(ValueError):
    """Raised when an update manifest cannot be generated safely."""


@dataclass(frozen=True)
class BuiltUpdateManifest:
    """A validated update manifest written for release publication."""

    path: Path
    manifest: UpdateManifest


def build_update_manifest(
    package_path: str | Path,
    output_path: str | Path,
    *,
    repository: str = "NineO1/AVDeck",
    release_tag: str | None = None,
    minimum_hub_version: str | None = None,
    released_at: datetime | None = None,
) -> BuiltUpdateManifest:
    """Create a validated latest manifest for one AVDeck release package."""
    try:
        package = validate_app_package(package_path)
    except AppPackageError as exc:
        raise UpdateManifestBuildError(
            f"Cannot publish an invalid app package: {exc}"
        ) from exc

    if (
        repository.count("/") != 1
        or any(not part for part in repository.split("/", 1))
        or any(char in repository for char in ("\\", "?", "#", " "))
    ):
        raise UpdateManifestBuildError(
            f"Invalid GitHub repository: {repository!r}"
        )

    manifest = package.manifest
    tag = release_tag or f"{manifest['appId']}-{manifest['version']}"
    if (
        not tag
        or any(character in tag for character in ("\\", "/", "?", "#", " "))
    ):
        raise UpdateManifestBuildError(f"Invalid release tag: {tag!r}")

    digest = hashlib.sha256()
    with package.archive_path.open("rb") as package_file:
        while chunk := package_file.read(1024 * 1024):
            digest.update(chunk)

    published_at = released_at or datetime.now(timezone.utc)
    if published_at.tzinfo is None:
        raise UpdateManifestBuildError(
            "released_at must include a timezone"
        )
    release_root = f"https://github.com/{repository}/releases"
    payload: dict[str, object] = {
        "formatVersion": 1,
        "appId": manifest["appId"],
        "latestVersion": manifest["version"],
        "packageUrl": (
            f"{release_root}/download/{tag}/{package.archive_path.name}"
        ),
        "sha256": digest.hexdigest(),
        "packageBytes": package.archive_path.stat().st_size,
        "releaseNotesUrl": f"{release_root}/tag/{tag}",
        "releasedAt": published_at.isoformat(timespec="seconds").replace(
            "+00:00", "Z"
        ),
    }
    if minimum_hub_version:
        payload["minimumHubVersion"] = minimum_hub_version

    update_manifest = validate_update_manifest(
        payload, expected_app_id=manifest["appId"]
    )
    destination = Path(output_path).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return BuiltUpdateManifest(destination, update_manifest)
