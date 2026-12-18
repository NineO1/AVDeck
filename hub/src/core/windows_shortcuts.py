"""Managed Windows Start Menu shortcuts for independent AVDeck apps."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Any, Callable, Mapping


class WindowsShortcutError(RuntimeError):
    """Raised when AVDeck cannot safely manage a Windows shortcut."""


@dataclass(frozen=True)
class ShortcutRecord:
    """Portable record used to remove an AVDeck-created shortcut."""

    relative_path: str

    def as_dict(self) -> dict[str, str]:
        return {"relativePath": self.relative_path}


class WindowsShortcutManager:
    """Create and remove Start Menu links without hardcoded user paths."""

    def __init__(
        self,
        start_menu_root: str | Path | None = None,
        writer: Callable[..., None] | None = None,
    ) -> None:
        self.start_menu_root = (
            Path(start_menu_root).resolve()
            if start_menu_root is not None
            else self._default_start_menu_root()
        )
        self._writer = writer

    @staticmethod
    def _default_start_menu_root() -> Path:
        if os.name != "nt":
            raise WindowsShortcutError(
                "Windows shortcuts are available only on Windows"
            )
        app_data = os.environ.get("APPDATA")
        if not app_data:
            raise WindowsShortcutError(
                "Windows APPDATA location is not available"
            )
        return (
            Path(app_data).resolve()
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs"
        )

    def create(
        self,
        app: Any,
        app_root: str | Path,
    ) -> ShortcutRecord | None:
        """Create or replace one AVDeck Start Menu shortcut."""
        config = dict(app.shortcut or {})
        if not config:
            return None

        root = Path(app_root).resolve()
        entry_point = (root / app.entry_point).resolve()
        icon_path = self._safe_child(root, config["iconPath"], "icon")
        working_directory = root
        if config.get("workingDirectory"):
            working_directory = self._safe_child(
                root, config["workingDirectory"], "working directory"
            )
            if not working_directory.is_dir():
                raise WindowsShortcutError(
                    f"Shortcut working directory is missing: "
                    f"{working_directory}"
                )
        if not entry_point.is_file():
            raise WindowsShortcutError(
                f"Shortcut entry point is missing: {entry_point}"
            )
        if not icon_path.is_file():
            raise WindowsShortcutError(
                f"Shortcut icon is missing: {icon_path}"
            )

        folder_name = self._safe_name(
            config["startMenuFolder"], "Start Menu folder"
        )
        display_name = self._safe_name(
            config["displayName"], "shortcut name"
        )
        relative_path = PurePath(folder_name, f"{display_name}.lnk")
        link_path = self.start_menu_root / relative_path
        link_path.parent.mkdir(parents=True, exist_ok=True)

        arguments = list(config.get("arguments", []))
        if entry_point.suffix.lower() == ".py":
            target = Path(sys.executable).resolve()
            arguments.insert(0, str(entry_point))
        else:
            target = entry_point

        try:
            self._write(
                link_path=link_path,
                target=target,
                arguments=subprocess.list2cmdline(arguments),
                working_directory=working_directory,
                icon_path=icon_path,
                description=app.name,
            )
        except Exception as exc:
            link_path.unlink(missing_ok=True)
            if isinstance(exc, WindowsShortcutError):
                raise
            raise WindowsShortcutError(
                f"Could not create Windows shortcut: {exc}"
            ) from exc
        return ShortcutRecord(relative_path.as_posix())

    def remove(self, record: Mapping[str, Any] | ShortcutRecord) -> None:
        """Remove only a shortcut recorded by AVDeck."""
        relative = (
            record.relative_path
            if isinstance(record, ShortcutRecord)
            else record.get("relativePath")
        )
        if not isinstance(relative, str):
            return

        shortcut_path = self.start_menu_root / PurePath(relative)
        try:
            shortcut_path.resolve().relative_to(
                self.start_menu_root.resolve()
            )
        except ValueError as exc:
            raise WindowsShortcutError(
                f"Invalid managed shortcut path: {relative}"
            ) from exc
        if shortcut_path.suffix.lower() != ".lnk":
            raise WindowsShortcutError(
                f"Managed shortcut path is not a .lnk file: {relative}"
            )

        shortcut_path.unlink(missing_ok=True)
        parent = shortcut_path.parent
        if parent != self.start_menu_root and parent.is_dir():
            try:
                parent.rmdir()
            except OSError:
                pass

    @staticmethod
    def _safe_name(value: str, label: str) -> str:
        if (
            not value
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', value)
            or value in {".", ".."}
            or value.rstrip(" .") != value
        ):
            raise WindowsShortcutError(f"Unsafe {label}: {value!r}")
        return value

    @staticmethod
    def _safe_child(root: Path, relative: str, label: str) -> Path:
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise WindowsShortcutError(
                f"Shortcut {label} escapes app root: {relative!r}"
            ) from exc
        return candidate

    def _write(self, **values: Any) -> None:
        if self._writer is not None:
            self._writer(**values)
            return

        try:
            from win32com.client import Dispatch
        except ImportError as exc:
            raise WindowsShortcutError(
                "PyWin32 is required to create Windows shortcuts"
            ) from exc

        link = Dispatch("WScript.Shell").CreateShortcut(
            str(values["link_path"])
        )
        link.TargetPath = str(values["target"])
        link.Arguments = values["arguments"]
        link.WorkingDirectory = str(values["working_directory"])
        link.IconLocation = str(values["icon_path"])
        link.Description = values["description"]
        link.save()
