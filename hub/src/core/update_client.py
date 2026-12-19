"""Secure, download-only client for AVDeck app update metadata and packages."""

from __future__ import annotations

import hashlib
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)

from .config_manager import get_config_manager
from .update_manifest import UpdateManifest, validate_update_manifest
from ..utils.path_resolver import get_resolver


MANIFEST_LIMIT_BYTES = 256 * 1024
DOWNLOAD_CHUNK_BYTES = 64 * 1024
USER_AGENT = "AVDeck-UpdateClient/1"


class UpdateClientError(RuntimeError):
    """Raised when update metadata or package retrieval is unsafe."""


class HttpsOnlyRedirectHandler(HTTPRedirectHandler):
    """Reject redirects that would leave HTTPS."""

    def redirect_request(
        self,
        req: Request,
        fp: BinaryIO,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Request | None:
        if urlparse(newurl).scheme.lower() != "https":
            raise UpdateClientError("Update redirect is not HTTPS")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@dataclass(frozen=True)
class DownloadedUpdate:
    """A verified package waiting for an explicit install/update request."""

    manifest: UpdateManifest
    package_path: Path


def parse_semantic_version(version: str) -> tuple[int, int, int]:
    """Return a comparable three-part semantic version."""
    parts = version.strip().split(".")
    if (
        len(parts) != 3
        or any(not part.isdigit() for part in parts)
        or any(part != "0" and part.startswith("0") for part in parts)
    ):
        raise ValueError(f"Invalid semantic version: {version!r}")
    return tuple(int(part) for part in parts)


class UpdateClient:
    """Fetch and verify update data without modifying installed apps."""

    def __init__(self, opener: Any | None = None) -> None:
        self._config_manager = get_config_manager()
        self._opener = opener or build_opener(HttpsOnlyRedirectHandler())

    def check_app(self, app_id: str) -> UpdateManifest | None:
        """Fetch and validate the enabled remote manifest for one app."""
        settings = self._source_settings(app_id)
        if settings is None:
            return None

        url = settings["manifestUrl"]
        timeout = settings["timeoutSeconds"]
        raw_manifest = self._download_bytes(
            url, MANIFEST_LIMIT_BYTES, timeout, "update manifest"
        )
        return validate_update_manifest(raw_manifest, expected_app_id=app_id)

    def updates_enabled(self) -> bool:
        """Return whether the online update registry permits checks."""
        registry = self._config_manager.load_config("updates")
        return bool(registry.get("enabled", False))

    def check_available_apps(
        self, installed_versions: Mapping[str, str]
    ) -> tuple[dict[str, UpdateManifest], dict[str, str]]:
        """Check installed apps and retain independent per-app failures."""
        available: dict[str, UpdateManifest] = {}
        failures: dict[str, str] = {}
        for app_id, current_version in installed_versions.items():
            try:
                manifest = self.check_app(app_id)
                if manifest is not None and parse_semantic_version(
                    manifest.latest_version
                ) > parse_semantic_version(current_version):
                    available[app_id] = manifest
            except (UpdateClientError, OSError, ValueError) as exc:
                failures[app_id] = str(exc)
        return available, failures

    def download_app(self, app_id: str) -> DownloadedUpdate | None:
        """Download and checksum a package, returning a temporary file."""
        manifest = self.check_app(app_id)
        if manifest is None:
            return None

        settings = self._source_settings(app_id)
        if settings is None:
            return None
        size_limit = min(
            settings["maxPackageBytes"],
            manifest.package_bytes,
        )
        if manifest.package_bytes > settings["maxPackageBytes"]:
            raise UpdateClientError(
                "Update package exceeds the configured size limit"
            )

        cache_path = Path(
            get_resolver().ensure_path_exists("cache")
        ) / "updates"
        cache_path.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.NamedTemporaryFile(
            prefix=f"{app_id}-",
            suffix=".avdapp",
            dir=cache_path,
            delete=False,
        )
        package_path = Path(temporary.name)
        temporary.close()

        digest = hashlib.sha256()
        byte_count = 0
        try:
            response = self._open(
                manifest.package_url, settings["timeoutSeconds"]
            )
            try:
                with package_path.open("wb") as output:
                    while chunk := response.read(DOWNLOAD_CHUNK_BYTES):
                        byte_count += len(chunk)
                        if byte_count > size_limit:
                            raise UpdateClientError(
                                "Update package exceeded its declared size"
                            )
                        digest.update(chunk)
                        output.write(chunk)
            finally:
                response.close()

            if byte_count != manifest.package_bytes:
                raise UpdateClientError(
                    "Downloaded package size does not match the manifest"
                )
            if digest.hexdigest() != manifest.sha256:
                raise UpdateClientError(
                    "Downloaded package checksum does not match the manifest"
                )

            return DownloadedUpdate(manifest, package_path)
        except Exception:
            package_path.unlink(missing_ok=True)
            raise

    def _source_settings(self, app_id: str) -> dict[str, int | str] | None:
        registry = self._config_manager.load_config("updates")
        if not registry.get("enabled", False):
            return None

        source = registry.get("apps", {}).get(app_id)
        if not isinstance(source, Mapping) or not source.get("enabled", False):
            return None

        defaults = registry.get("defaults", {})
        return {
            "manifestUrl": str(source["manifestUrl"]),
            "timeoutSeconds": int(
                source.get(
                    "timeoutSeconds", defaults.get("timeoutSeconds", 30)
                )
            ),
            "maxPackageBytes": int(
                source.get(
                    "maxPackageBytes",
                    defaults.get("maxPackageBytes", 512 * 1024 * 1024),
                )
            ),
        }

    def _download_bytes(
        self,
        url: str,
        maximum_bytes: int,
        timeout: int,
        description: str,
    ) -> bytes:
        response = self._open(url, timeout)
        try:
            data = response.read(maximum_bytes + 1)
        finally:
            response.close()

        if len(data) > maximum_bytes:
            raise UpdateClientError(
                f"{description.capitalize()} exceeds the allowed size"
            )
        return data

    def _open(self, url: str, timeout: int) -> Any:
        if urlparse(url).scheme.lower() != "https":
            raise UpdateClientError("Update URLs must use HTTPS")

        request = Request(url, headers={"User-Agent": USER_AGENT})
        try:
            response = self._opener.open(request, timeout=timeout)
        except HTTPError as exc:
            raise UpdateClientError(
                f"Update server returned HTTP {exc.code}"
            ) from exc
        except URLError as exc:
            raise UpdateClientError(f"Could not reach update server: {exc}") from exc

        final_scheme = urlparse(response.geturl()).scheme.lower()
        if final_scheme != "https":
            response.close()
            raise UpdateClientError("Update redirect is not HTTPS")
        return response
