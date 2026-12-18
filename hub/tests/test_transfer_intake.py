import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.core.transfer_intake import (
    IntakeEndpoint,
    TransferIntakeClient,
    TransferIntakeServer,
    TransferIntakeService,
    TransferSubmission,
    parse_transfer_submission,
)


class TransferIntakeTests(unittest.TestCase):
    def test_parses_standard_source_app_command(self) -> None:
        submission = parse_transfer_submission(
            [
                "--submit-transfer",
                "jobs/transfer.json",
                "--source-root",
                "jobs",
            ]
        )

        self.assertEqual(
            submission.manifest_path, Path("jobs/transfer.json")
        )
        self.assertEqual(submission.source_root, Path("jobs"))

    def test_service_prepares_and_delivers_all_destinations(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            manifest_path = root / "transfer.json"
            manifest_path.write_text("{}", encoding="utf-8")
            prepared = Mock()
            prepared.manifest.transfer_id = "transfer-1"
            prepared.manifest.destinations = ("transcod", "captiona")
            coordinator = Mock()
            coordinator.prepare_transfer.return_value = prepared
            coordinator.deliver_transfer.return_value = True
            service = TransferIntakeService(
                app_manager=Mock(), coordinator=coordinator
            )

            response = service.submit(
                TransferSubmission(manifest_path, root)
            )

        self.assertTrue(response["accepted"])
        self.assertEqual(
            response["delivered"], ["transcod", "captiona"]
        )
        self.assertEqual(coordinator.deliver_transfer.call_count, 2)

    def test_running_hub_ipc_accepts_transfer_request(self) -> None:
        service = Mock()
        service.handle_request.return_value = {
            "accepted": True,
            "transferId": "transfer-1",
            "delivered": ["transcod"],
        }
        server = TransferIntakeServer(
            IntakeEndpoint("127.0.0.1", 0, 2), service
        )
        server.start()
        self.addCleanup(server.stop)
        client = TransferIntakeClient(
            IntakeEndpoint(
                "127.0.0.1", int(server.bound_port), 2
            )
        )

        response = client.submit(
            TransferSubmission(
                Path("transfer_manifest.json"), Path("source")
            )
        )

        self.assertTrue(response["accepted"])
        request = service.handle_request.call_args.args[0]
        self.assertEqual(request["protocol"], "avdeck-transfer-submit")
        self.assertEqual(request["protocolVersion"], 1)


if __name__ == "__main__":
    unittest.main()
