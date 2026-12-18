"""Validation for standalone-app handoff manifests."""

from __future__ import annotations

import json
import hashlib
import os
import shutil
import socket
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

from jsonschema import Draft7Validator, FormatChecker

from ..utils.path_resolver import get_resolver


class TransferManifestError(ValueError):
    """Raised when an inter-app transfer manifest is unsafe or invalid."""


class TransferDeliveryError(RuntimeError):
    """Raised when a transfer cannot be delivered to an installed app."""


@dataclass(frozen=True)
class TransferManifest:
    """Validated transfer metadata; files remain owned by the source app."""

    transfer_id: str
    source_app: str
    destinations: tuple[str, ...]
    action: str
    files: tuple[dict[str, Any], ...]
    manifest: dict[str, Any]


@dataclass(frozen=True)
class PreparedTransfer:
    """A verified transfer staged for one or more installed destinations."""

    manifest: TransferManifest
    staging_path: Path
    destination_files: dict[str, tuple[str, ...]]


def _load_schema() -> dict[str, Any]:
    schema_path = (
        Path(get_resolver().get_path("config_schema"))
        / "transfer_manifest_schema.json"
    )
    try:
        with schema_path.open(encoding="utf-8-sig") as schema_file:
            return json.load(schema_file)
    except (OSError, json.JSONDecodeError) as exc:
        raise TransferManifestError(
            f"Could not load transfer manifest schema: {exc}"
        ) from exc


def validate_transfer_manifest(
    raw_manifest: str | bytes | Mapping[str, Any],
) -> TransferManifest:
    """Validate a source app's transfer description without reading files."""
    if isinstance(raw_manifest, bytes):
        try:
            raw_manifest = raw_manifest.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise TransferManifestError(
                "Transfer manifest is not valid UTF-8"
            ) from exc

    if isinstance(raw_manifest, str):
        try:
            manifest = json.loads(raw_manifest)
        except json.JSONDecodeError as exc:
            raise TransferManifestError(
                f"Transfer manifest is not valid JSON: {exc.msg}"
            ) from exc
    elif isinstance(raw_manifest, Mapping):
        manifest = dict(raw_manifest)
    else:
        raise TransferManifestError(
            "Transfer manifest must be JSON or a mapping"
        )

    errors = sorted(
        Draft7Validator(
            _load_schema(), format_checker=FormatChecker()
        ).iter_errors(manifest),
        key=lambda error: list(error.absolute_path),
    )
    if errors:
        location = ".".join(str(part) for part in errors[0].absolute_path)
        suffix = f" at {location}" if location else ""
        raise TransferManifestError(
            f"Invalid transfer manifest{suffix}: {errors[0].message}"
        )

    paths: list[str] = []
    for file_entry in manifest["files"]:
        path = file_entry["path"]
        parsed = PurePosixPath(path)
        if (
            parsed.is_absolute()
            or "\\" in path
            or ".." in parsed.parts
            or parsed.as_posix() != path
        ):
            raise TransferManifestError(f"Unsafe transfer file path: {path!r}")
        if Path(file_entry["fileName"]).name != file_entry["fileName"]:
            raise TransferManifestError(
                f"Unsafe file name: {file_entry['fileName']!r}"
            )
        if file_entry["fileName"] != parsed.name:
            raise TransferManifestError(
                f"File name does not match path for {path!r}"
            )
        paths.append(path)

    if len(paths) != len(set(paths)):
        raise TransferManifestError("Transfer manifest contains duplicate files")

    return TransferManifest(
        transfer_id=manifest["transferId"],
        source_app=manifest["source"]["appId"],
        destinations=tuple(manifest["destinations"]),
        action=manifest["action"],
        files=tuple(manifest["files"]),
        manifest=manifest,
    )


def _verify_source_file(
    source_root: Path, relative_path: str, expected: dict[str, Any]
) -> Path:
    candidate = (source_root / PurePosixPath(relative_path)).resolve()
    try:
        candidate.relative_to(source_root)
    except ValueError as exc:
        raise TransferManifestError(
            f"Transfer file escapes source root: {relative_path!r}"
        ) from exc

    if not candidate.is_file():
        raise TransferManifestError(
            f"Transfer source file is missing: {relative_path}"
        )
    if candidate.stat().st_size != expected["byteSize"]:
        raise TransferManifestError(
            f"Transfer file size mismatch: {relative_path}"
        )

    digest = hashlib.sha256()
    with candidate.open("rb") as source_file:
        while chunk := source_file.read(1024 * 1024):
            digest.update(chunk)
    if digest.hexdigest() != expected["sha256"]:
        raise TransferManifestError(
            f"Transfer file checksum mismatch: {relative_path}"
        )
    return candidate


class TransferCoordinator:
    """Verify source files and prepare handoffs for installed apps."""

    def __init__(self, app_manager: Any, resolver: Any | None = None) -> None:
        self.app_manager = app_manager
        self.resolver = resolver or get_resolver()

    def deliver_transfer(
        self,
        prepared: PreparedTransfer,
        destination_id: str,
        ipc_sender: Any | None = None,
    ) -> bool:
        """Launch or wake one independent destination app with a handoff."""
        if destination_id not in prepared.manifest.destinations:
            raise TransferDeliveryError(
                f"{destination_id} is not a transfer destination"
            )

        app = self.app_manager.get_app(destination_id)
        if app is None or not app.installed:
            raise TransferDeliveryError(
                f"Destination app is not installed: {destination_id}"
            )

        handoff = dict(app.handoff or {})
        if prepared.manifest.action not in handoff.get("actions", []):
            raise TransferDeliveryError(
                f"{destination_id} does not support "
                f"{prepared.manifest.action!r} handoffs"
            )

        manifest_path = prepared.staging_path / "transfer_manifest.json"
        if not manifest_path.is_file():
            raise TransferDeliveryError(
                "Prepared transfer manifest is missing"
            )

        running = self.app_manager.is_app_running(destination_id)
        if not running:
            return self.app_manager.launch_app(
                destination_id,
                [
                    "--avdeck-transfer",
                    str(manifest_path),
                    "--avdeck-destination",
                    destination_id,
                ],
            )

        ipc = handoff.get("ipc")
        if not isinstance(ipc, dict):
            raise TransferDeliveryError(
                f"{destination_id} has no running-app IPC endpoint"
            )

        payload = {
            "protocol": "avdeck-handoff",
            "protocolVersion": 1,
            "transferId": prepared.manifest.transfer_id,
            "sourceApp": prepared.manifest.source_app,
            "destinationApp": destination_id,
            "action": prepared.manifest.action,
            "manifestPath": str(manifest_path),
            "files": list(
                prepared.destination_files.get(destination_id, ())
            ),
        }
        sender = ipc_sender or self._send_local_ipc
        return sender(ipc, payload)

    @staticmethod
    def _send_local_ipc(
        ipc: Mapping[str, Any], payload: Mapping[str, Any]
    ) -> bool:
        if ipc.get("transport") != "localhost-tcp":
            raise TransferDeliveryError(
                f"Unsupported handoff IPC transport: {ipc.get('transport')}"
            )

        host = str(ipc["host"])
        port = int(ipc["port"])
        timeout = float(ipc.get("timeoutSeconds", 5))
        request = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
        try:
            with socket.create_connection((host, port), timeout=timeout) as conn:
                conn.settimeout(timeout)
                conn.sendall(request)
                response = conn.recv(4096)
        except OSError as exc:
            raise TransferDeliveryError(
                f"Could not reach destination app handoff endpoint: {exc}"
            ) from exc

        try:
            acknowledgement = json.loads(response.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TransferDeliveryError(
                "Destination app returned an invalid handoff response"
            ) from exc
        if acknowledgement.get("accepted") is not True:
            raise TransferDeliveryError(
                acknowledgement.get("error")
                or "Destination app rejected the handoff"
            )
        return True

    def prepare_transfer(
        self,
        raw_manifest: str | bytes | Mapping[str, Any],
        source_root: str | Path,
    ) -> PreparedTransfer:
        """Verify a transfer and atomically stage its handoff manifest."""
        transfer = validate_transfer_manifest(raw_manifest)
        root = Path(source_root).resolve()
        if not root.is_dir():
            raise TransferManifestError(
                f"Transfer source root is not a directory: {root}"
            )

        destination_files: dict[str, tuple[str, ...]] = {}
        for destination_id in transfer.destinations:
            app = self.app_manager.get_app(destination_id)
            if app is None or not app.installed:
                raise TransferManifestError(
                    f"Destination app is not installed: {destination_id}"
                )

            accepted = set(app.accepts_from)
            selected = tuple(
                file_entry["path"]
                for file_entry in transfer.files
                if accepted.intersection(file_entry["capabilities"])
            )
            if not selected:
                raise TransferManifestError(
                    f"{destination_id} cannot accept any transfer files"
                )
            destination_files[destination_id] = selected

        resolved_files: dict[str, str] = {}
        for file_entry in transfer.files:
            resolved = _verify_source_file(root, file_entry["path"], file_entry)
            resolved_files[file_entry["path"]] = str(resolved)

        prepared_manifest = dict(transfer.manifest)
        metadata = dict(prepared_manifest.get("metadata") or {})
        metadata["avdeck"] = {
            "protocolVersion": 1,
            "preparedAt": datetime.now(timezone.utc).isoformat(),
            "sourceRoot": str(root),
            "resolvedFiles": resolved_files,
            "destinationFiles": destination_files,
        }
        prepared_manifest["metadata"] = metadata

        project_root = Path(self.resolver.ensure_path_exists("projects")).resolve()
        transfer_path = project_root / transfer.transfer_id
        if transfer_path.exists():
            raise TransferManifestError(
                f"Transfer has already been prepared: {transfer.transfer_id}"
            )

        staging_path = Path(
            tempfile.mkdtemp(
                prefix=f".{transfer.transfer_id}-transfer-",
                dir=project_root,
            )
        )
        try:
            manifest_path = staging_path / "transfer_manifest.json"
            temporary_path = staging_path / "transfer_manifest.tmp"
            temporary_path.write_text(
                json.dumps(prepared_manifest, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            os.replace(temporary_path, manifest_path)
            staging_path.rename(transfer_path)
        except Exception:
            if staging_path.exists():
                shutil.rmtree(staging_path)
            raise

        return PreparedTransfer(
            manifest=transfer,
            staging_path=transfer_path,
            destination_files=destination_files,
        )