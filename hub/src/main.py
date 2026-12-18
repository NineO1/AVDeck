"""Application entry point for the AVDeck hub."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


SOURCE_DIRECTORY = Path(__file__).resolve().parent

if __package__:
    from .core.app_manager import get_app_manager
    from .core.config_manager import get_config_manager
    from .utils.logger import get_logger, initialize_logging
    from .utils.path_resolver import get_resolver
else:
    HUB_DIRECTORY = str(SOURCE_DIRECTORY.parent)
    if HUB_DIRECTORY not in sys.path:
        sys.path.insert(0, HUB_DIRECTORY)

    from src.core.app_manager import get_app_manager
    from src.core.config_manager import get_config_manager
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

    try:
        services = initialize_runtime()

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
    except Exception:
        logging.getLogger("AVDeck").exception("Unexpected AVDeck startup failure")
        _show_startup_error(
            "An unexpected error occurred. See shared/data/logs/avdeck.log "
            "for details."
        )
        return 1
    finally:
        if services is not None:
            services.app_manager.close_all_apps()


if __name__ == "__main__":
    raise SystemExit(run())