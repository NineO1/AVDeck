#!/usr/bin/env python
"""Standalone AVDeck package lifecycle demo."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


VERSION = "1.0.0"


def smoke_test() -> int:
    print(
        json.dumps(
            {
                "appId": os.environ.get("AVDECK_APP_ID"),
                "avdeckHome": os.environ.get("AVDECK_HOME"),
                "version": VERSION,
                "workingDirectory": str(Path.cwd()),
            },
            sort_keys=True,
        )
    )
    return 0


def run_window() -> int:
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

    application = QApplication(sys.argv)
    window = QWidget()
    window.setWindowTitle("AVDeck Demo")
    window.resize(480, 260)

    layout = QVBoxLayout(window)
    title = QLabel(f"AVDeck Demo {VERSION}")
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title.setStyleSheet("font-size: 22px; font-weight: 700;")
    detail = QLabel(
        "Package, shortcut, launch, update, and uninstall lifecycle ready."
    )
    detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
    detail.setWordWrap(True)
    layout.addStretch(1)
    layout.addWidget(title)
    layout.addWidget(detail)
    layout.addStretch(1)

    window.show()
    return application.exec()


def main() -> int:
    if "--avdeck-smoke-test" in sys.argv[1:]:
        return smoke_test()
    return run_window()


if __name__ == "__main__":
    raise SystemExit(main())
