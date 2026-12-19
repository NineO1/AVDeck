"""Application entry point for the AVDeck hub."""

from __future__ import annotations

import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


SOURCE_DIRECTORY = Path(__file__).resolve().parent

if __package__:
    from .core.app_manager import get_app_manager
    from .core.ai_service import AIBrokerServer, AIService
    from .core.config_manager import get_config_manager
    from .core.file_transfer import TransferCoordinator
    from .core.transfer_intake import (
        IntakeEndpoint,
        TransferIntakeClient,
        TransferIntakeConnectionError,
        TransferIntakeError,
        TransferIntakeServer,
        TransferIntakeService,
        parse_transfer_submission,
    )
    from .utils.logger import get_logger, initialize_logging
    from .utils.path_resolver import get_resolver
else:
    HUB_DIRECTORY = str(SOURCE_DIRECTORY.parent)
    if HUB_DIRECTORY not in sys.path:
        sys.path.insert(0, HUB_DIRECTORY)

    from src.core.app_manager import get_app_manager
    from src.core.ai_service import AIBrokerServer, AIService
    from src.core.config_manager import get_config_manager
    from src.core.file_transfer import TransferCoordinator
    from src.core.transfer_intake import (
        IntakeEndpoint,
        TransferIntakeClient,
        TransferIntakeConnectionError,
        TransferIntakeError,
        TransferIntakeServer,
        TransferIntakeService,
        parse_transfer_submission,
    )
    from src.utils.logger import get_logger, initialize_logging
    from src.utils.path_resolver import get_resolver


REQUIRED_RUNTIME_PATHS = ("apps", "projects", "cache", "exports", "logs")


class StartupError(RuntimeError):
    """Raised when AVDeck cannot initialize safely."""


@dataclass(frozen=True)
class RuntimeServices:
    """Objects created while initializing AVDeck."""

    app_manager: Any
    hub_config: dict[str, Any]
    theme_config: dict[str, Any]


def initialize_runtime() -> RuntimeServices:
    """Initialize portable paths, configuration, logging, and app discovery."""
    resolver = get_resolver()

    for path_key in REQUIRED_RUNTIME_PATHS:
        try:
            resolver.ensure_path_exists(path_key)
        except (KeyError, OSError) as exc:
            raise StartupError(
                f"Could not prepare the '{path_key}' directory: {exc}"
            ) from exc

    root_logger = initialize_logging()
    root_logger.setLevel(logging.DEBUG)
    logger = get_logger(__name__)
    logger.info("AVDeck runtime initialization started")

    config_manager = get_config_manager()
    hub_config = config_manager.load_config("hub")
    theme_config = config_manager.load_config("theme")

    missing_hub_sections = [
        section
        for section in ("hub", "ui", "paths", "performance", "apps")
        if section not in hub_config
    ]
    if missing_hub_sections:
        raise StartupError(
            "Hub configuration is missing required sections: "
            + ", ".join(missing_hub_sections)
        )

    if "colors" not in theme_config or "typography" not in theme_config:
        raise StartupError("Theme configuration is incomplete")

    app_manager = get_app_manager()
    logger.info(
        "AVDeck runtime initialized with %d installed app(s)",
        len(app_manager.get_installed_apps()),
    )
    return RuntimeServices(app_manager, hub_config, theme_config)


def _show_startup_error(message: str) -> None:
    """Show a startup error before the main window is available."""
    try:
        from PyQt6.QtWidgets import QMessageBox

        QMessageBox.critical(None, "AVDeck could not start", message)
    except ImportError:
        print(f"AVDeck could not start: {message}", file=sys.stderr)


def run(
    window_factory: Callable[[RuntimeServices], Any] | None = None,
) -> int:
    """Run the AVDeck desktop application."""
    services: RuntimeServices | None = None
    intake_server: TransferIntakeServer | None = None
    ai_broker: AIBrokerServer | None = None
    close_apps_on_exit = True

    try:
        submission = parse_transfer_submission(sys.argv[1:])
        if submission is not None:
            config_manager = get_config_manager()
            hub_config = config_manager.load_config("hub")
            endpoint = IntakeEndpoint.from_hub_config(hub_config)
            client = TransferIntakeClient(endpoint)
            try:
                response = client.submit(submission)
            except TransferIntakeConnectionError:
                services = initialize_runtime()
                close_apps_on_exit = False
                coordinator = TransferCoordinator(
                    services.app_manager, get_resolver()
                )
                response = TransferIntakeService(
                    services.app_manager,
                    get_resolver(),
                    coordinator,
                ).submit(submission)

            print(json.dumps(response, ensure_ascii=False))
            return 0 if response.get("accepted") else 1

        services = initialize_runtime()
        intake_service = TransferIntakeService(
            services.app_manager, get_resolver()
        )
        intake_server = TransferIntakeServer(
            IntakeEndpoint.from_hub_config(services.hub_config),
            intake_service,
        )
        try:
            intake_server.start()
        except OSError as exc:
            raise StartupError(
                f"Could not start AVDeck transfer intake: {exc}"
            ) from exc

        ai_config = get_config_manager().load_config("ai")
        ai_broker = AIBrokerServer(
            AIService(),
            ai_config["broker"]["host"],
            ai_config["broker"]["port"],
        )
        try:
            ai_broker.start()
        except OSError as exc:
            logger = get_logger(__name__)
            logger.warning(
                "Optional AI broker could not start: %s", exc
            )

        try:
            from PyQt6.QtWidgets import QApplication
        except ImportError as exc:
            raise StartupError(
                "PyQt6 is not installed. Restore the AVDeck Hub dependencies."
            ) from exc

        qt_application = QApplication.instance() or QApplication(sys.argv)

        if window_factory is None:
            if __package__:
                from .ui.main_window import MainWindow
            else:
                from src.ui.main_window import MainWindow

            window_factory = lambda runtime: MainWindow(runtime)

        main_window = window_factory(services)
        main_window.show()
        exit_code = qt_application.exec()
        get_logger(__name__).info("AVDeck stopped with exit code %d", exit_code)
        return exit_code
    except StartupError as exc:
        _show_startup_error(str(exc))
        return 1
    except TransferIntakeError as exc:
        logging.getLogger("AVDeck").warning(
            "AVDeck transfer submission failed: %s", exc
        )
        print(f"AVDeck transfer failed: {exc}", file=sys.stderr)
        return 1
    except Exception:
        logging.getLogger("AVDeck").exception("Unexpected AVDeck startup failure")
        _show_startup_error(
            "An unexpected error occurred. See shared/data/logs/avdeck.log "
            "for details."
        )
        return 1
    finally:
        if ai_broker is not None:
            ai_broker.stop()
        if intake_server is not None:
            intake_server.stop()
        if services is not None and close_apps_on_exit:
            services.app_manager.close_all_apps()


if __name__ == "__main__":
    raise SystemExit(run())