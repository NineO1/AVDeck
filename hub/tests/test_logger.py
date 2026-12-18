import logging
import sys
import unittest
from pathlib import Path


HUB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HUB_ROOT))

from src.utils.logger import get_logger, initialize_logging
from src.utils.path_resolver import get_resolver


class LoggerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root_logger = initialize_logging()
        self.logger = get_logger("tests")

    def test_logger_writes_message_to_avdeck_log(self) -> None:
        marker = "AVDECK_LOGGER_TEST_MARKER"
        self.logger.info(marker)

        for handler in self.root_logger.handlers:
            handler.flush()

        log_file = Path(get_resolver().get_path("logs")) / "avdeck.log"
        self.assertTrue(log_file.is_file())
        self.assertIn(marker, log_file.read_text(encoding="utf-8"))

    def test_file_handler_is_debug_capable(self) -> None:
        file_handlers = [
            handler
            for handler in self.root_logger.handlers
            if isinstance(handler, logging.handlers.RotatingFileHandler)
        ]

        self.assertEqual(len(file_handlers), 1)
        self.assertLessEqual(file_handlers[0].level, logging.DEBUG)


if __name__ == "__main__":
    unittest.main()
