"""Local source-app submission boundary for AVDeck handoffs."""

from __future__ import annotations

import json
import socket
import socketserver
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .file_transfer import (
    TransferCoordinator,
    TransferDeliveryError,
    TransferManifestError,
)
from ..utils.logger import get_logger
from ..utils.path_resolver import get_resolver


MAX_REQUEST_BYTES = 256 * 1024
PROTOCOL = "avdeck-transfer-submit"
PROTOCOL_VERSION = 1
logger = get_logger(__name__)


class TransferIntakeError(RuntimeError):
    """Raised when AVDeck cannot accept a source-app handoff request."""


class TransferIntakeConnectionError(TransferIntakeError):
    """Raised when a running AVDeck intake endpoint cannot be reached."""


@dataclass(frozen=True)
class TransferSubmission:
    """Command-line transfer request from an independent source app."""

    manifest_path: Path
    source_root: Path


@dataclass(frozen=True)
class IntakeEndpoint:
    """Loopback endpoint used by the running AVDeck Hub."""

    host: str
    port: int
    timeout_seconds: float

    @classmethod
    def from_hub_config(cls, config: Mapping[str, Any]) -> "IntakeEndpoint":
        handoff = dict(config.get("integration", {}).get("handoff", {}))
        if not handoff:
            raise TransferIntakeError(
                "Hub handoff intake endpoint is not configured"
            )
        return cls(
            host=str(handoff["host"]),
            port=int(handoff["port"]),
            timeout_seconds=float(handoff["timeoutSeconds"]),
        )


class TransferIntakeService:
    """Validate, prepare, and deliver one source-app transfer submission."""

    def __init__(
        self,
        app_manager: Any,
        resolver: Any | None = None,
        coordinator: TransferCoordinator | None = None,
    ) -> None:
        self.coordinator = coordinator or TransferCoordinator(
            app_manager, resolver or get_resolver()
        )

    def submit(self, submission: TransferSubmission) -> dict[str, Any]:
        manifest_path = submission.manifest_path.resolve()
        source_root = submission.source_root.resolve()
        if not manifest_path.is_file():
            raise TransferIntakeError(
                f"Transfer manifest is missing: {manifest_path}"
            )
        if not source_root.is_dir():
            raise TransferIntakeError(
                f"Transfer source root is missing: {source_root}"
            )

        try:
            raw_manifest = manifest_path.read_bytes()
            prepared = self.coordinator.prepare_transfer(
                raw_manifest, source_root
            )
        except (OSError, TransferManifestError) as exc:
            raise TransferIntakeError(str(exc)) from exc

        delivered: list[str] = []
        failed: dict[str, str] = {}
        for destination_id in prepared.manifest.destinations:
            try:
                accepted = self.coordinator.deliver_transfer(
                    prepared, destination_id
                )
                if not accepted:
                    raise TransferDeliveryError(
                        "Destination rejected the handoff"
                    )
                delivered.append(destination_id)
            except (TransferDeliveryError, OSError) as exc:
                failed[destination_id] = str(exc)

        result = {
            "accepted": not failed,
            "transferId": prepared.manifest.transfer_id,
            "delivered": delivered,
        }
        if failed:
            result["failed"] = failed
        return result

    def handle_request(self, payload: Any) -> dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise TransferIntakeError("Transfer request must be a JSON object")
        if payload.get("protocol") != PROTOCOL:
            raise TransferIntakeError("Unsupported transfer protocol")
        if payload.get("protocolVersion") != PROTOCOL_VERSION:
            raise TransferIntakeError("Unsupported transfer protocol version")

        manifest_path = payload.get("manifestPath")
        source_root = payload.get("sourceRoot")
        if not isinstance(manifest_path, str) or not isinstance(
            source_root, str
        ):
            raise TransferIntakeError(
                "Transfer request requires manifestPath and sourceRoot"
            )
        return self.submit(
            TransferSubmission(Path(manifest_path), Path(source_root))
        )


class _IntakeRequestHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        raw = self.rfile.readline(MAX_REQUEST_BYTES + 1)
        if len(raw) > MAX_REQUEST_BYTES:
            self._reply(
                {
                    "accepted": False,
                    "error": "Transfer request is too large",
                }
            )
            return

        try:
            payload = json.loads(raw.decode("utf-8-sig"))
            response = self.server.service.handle_request(payload)
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            TransferIntakeError,
            OSError,
        ) as exc:
            logger.warning("Rejected transfer intake: %s", exc)
            response = {"accepted": False, "error": str(exc)}
        self._reply(response)

    def _reply(self, response: Mapping[str, Any]) -> None:
        data = json.dumps(response, ensure_ascii=False).encode("utf-8")
        self.wfile.write(data)
        self.wfile.flush()


class _ThreadedTcpServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class TransferIntakeServer:
    """Background localhost-only server for running AVDeck instances."""

    def __init__(
        self, endpoint: IntakeEndpoint, service: TransferIntakeService
    ) -> None:
        self.endpoint = endpoint
        self.service = service
        self._server: _ThreadedTcpServer | None = None
        self._thread: threading.Thread | None = None
        self.bound_port: int | None = None

    def start(self) -> None:
        if self._server is not None:
            return
        server = _ThreadedTcpServer(
            (self.endpoint.host, self.endpoint.port),
            _IntakeRequestHandler,
        )
        self.bound_port = int(server.server_address[1])
        server.service = self.service
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever,
            name="AVDeck-Transfer-Intake",
            daemon=True,
        )
        self._thread.start()
        logger.info(
            "AVDeck transfer intake listening on %s:%d",
            self.endpoint.host,
            self.bound_port or self.endpoint.port,
        )

    def stop(self) -> None:
        if self._server is None:
            return
        self._server.shutdown()
        self._server.server_close()
        self._server = None
        self.bound_port = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None


class TransferIntakeClient:
    """Submit a handoff to an already-running AVDeck process."""

    def __init__(self, endpoint: IntakeEndpoint) -> None:
        self.endpoint = endpoint

    def submit(self, submission: TransferSubmission) -> dict[str, Any]:
        payload = {
            "protocol": PROTOCOL,
            "protocolVersion": PROTOCOL_VERSION,
            "manifestPath": str(submission.manifest_path.resolve()),
            "sourceRoot": str(submission.source_root.resolve()),
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n"
        try:
            with socket.create_connection(
                (self.endpoint.host, self.endpoint.port),
                timeout=self.endpoint.timeout_seconds,
            ) as connection:
                connection.settimeout(self.endpoint.timeout_seconds)
                connection.sendall(data)
                chunks: list[bytes] = []
                byte_count = 0
                while chunk := connection.recv(8192):
                    byte_count += len(chunk)
                    if byte_count > MAX_REQUEST_BYTES:
                        raise TransferIntakeError(
                            "AVDeck returned an oversized response"
                        )
                    chunks.append(chunk)
        except OSError as exc:
            raise TransferIntakeConnectionError(
                f"AVDeck intake endpoint is unavailable: {exc}"
            ) from exc

        try:
            response = json.loads(b"".join(chunks).decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TransferIntakeError(
                "AVDeck returned an invalid handoff response"
            ) from exc
        if not isinstance(response, dict):
            raise TransferIntakeError("AVDeck returned an invalid response")
        return response


def parse_transfer_submission(
    arguments: list[str],
) -> TransferSubmission | None:
    """Parse the standard source-app command-line submission arguments."""
    if "--submit-transfer" not in arguments:
        return None
    try:
        manifest_index = arguments.index("--submit-transfer") + 1
        root_index = arguments.index("--source-root") + 1
        manifest_path = arguments[manifest_index]
        source_root = arguments[root_index]
    except (ValueError, IndexError) as exc:
        raise TransferIntakeError(
            "Usage: AVDeck --submit-transfer <manifest> "
            "--source-root <directory>"
        ) from exc
    return TransferSubmission(Path(manifest_path), Path(source_root))
