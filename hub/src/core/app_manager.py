"""
App Manager Module

Discovers, manages, and launches AVDeck apps.
Handles app lifecycle: discovery, launch, close, status tracking.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from copy import deepcopy
from pathlib import Path
from typing import Dict, List, Optional
from uuid import uuid4

from .app_package import (
    AppPackageError,
    extract_validated_app_package,
    validate_app_package,
)
from .app_registry import App, AppRegistry, AppStatus
from .config_manager import get_config_manager
from .windows_shortcuts import WindowsShortcutManager, WindowsShortcutError
from ..utils.logger import get_logger
from ..utils.path_resolver import get_resolver

logger = get_logger(__name__)


class AppUninstallError(ValueError):
    """Raised when AVDeck cannot safely uninstall an app."""


class AppUpdateError(ValueError):
    """Raised when AVDeck cannot safely update an app."""


def _same_value_type(value: object, other: object) -> bool:
    if isinstance(value, bool) or isinstance(other, bool):
        return isinstance(value, bool) and isinstance(other, bool)
    return isinstance(value, type(other))


def _merge_compatible_settings(
    defaults: object, previous: object
) -> object:
    """Keep previous values only where the incoming setting shape remains."""
    if isinstance(defaults, dict) and isinstance(previous, dict):
        merged = deepcopy(defaults)
        for key, default_value in defaults.items():
            if key in previous:
                old_value = previous[key]
                if (
                    isinstance(default_value, dict)
                    and isinstance(old_value, dict)
                ):
                    merged[key] = _merge_compatible_settings(
                        default_value, old_value
                    )
                elif _same_value_type(default_value, old_value):
                    merged[key] = deepcopy(old_value)
        return merged
    return deepcopy(defaults)


def _parse_version(version: str) -> tuple[int, int, int]:
    parts = version.split(".")
    if (
        len(parts) != 3
        or any(not part.isdigit() for part in parts)
        or any(part != "0" and part.startswith("0") for part in parts)
    ):
        raise AppUpdateError(f"Invalid semantic version: {version!r}")
    return tuple(int(part) for part in parts)


class AppManager:
    """
    Manages AVDeck applications.
    Discovers, launches, closes, and tracks app status.
    """

    _instance: Optional['AppManager'] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(AppManager, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self._resolver = get_resolver()
        self._config_manager = get_config_manager()
        self._registry = AppRegistry()
        self._running_processes: Dict[str, subprocess.Popen] = {}
        self.last_launch_error: str | None = None
        self._shortcut_manager = WindowsShortcutManager()

        # Discover installed apps
        self._discover_apps()
        self._initialized = True
        logger.info(f"AppManager initialized with {len(self._registry)} apps")

    def _discover_apps(self) -> None:
        """
        Discover all installed apps in apps/ folder.
        Loads each app's config and adds to registry.
        """
        candidates: set[Path] = set()
        apps_dir = Path(self._resolver.get_path('apps'))
        if apps_dir.exists():
            candidates.update(
                path.resolve() for path in apps_dir.iterdir() if path.is_dir()
            )
        for app_id in self._configured_install_paths():
            candidates.add(self._resolve_install_path(app_id))

        discovered_count = 0
        for app_folder in sorted(candidates):
            config_file = app_folder / 'config.json'
            if not config_file.is_file():
                logger.debug(f"No config.json found in {app_folder}, skipping")
                continue

            try:
                with config_file.open(encoding="utf-8-sig") as config_handle:
                    config = json.load(config_handle)
                if not self._config_manager.validate_config(config, "app"):
                    logger.error(f"Invalid app config in {app_folder}")
                    continue
                app_id = config.get("appId", app_folder.name)
                config.setdefault("paths", {})["appRoot"] = self._portable_path(
                    app_folder
                )
                app = App.from_config(app_id, config)
                self._registry.add_app(app)
                discovered_count += 1
                logger.info(f"Discovered app: {app.name} (v{app.version})")
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                logger.error(f"Failed to load app from {app_folder}: {exc}")

        logger.info(f"App discovery complete: {discovered_count} apps found")

    def _configured_install_paths(self) -> dict[str, str]:
        """Return Hub-owned per-app installation paths."""
        try:
            hub_config = self._config_manager.load_config("hub")
        except Exception:
            return {}
        return dict(
            hub_config.get("apps", {}).get("installPaths", {})
        )

    def _resolve_install_path(self, app_id: str) -> Path:
        raw_path = self._configured_install_paths().get(
            app_id, f"apps/{app_id}"
        )
        path = Path(raw_path)
        if not path.is_absolute():
            path = Path(self._resolver.get_base_path()) / path
        return path.resolve()

    def _resolve_app_root(self, app: App) -> Path:
        raw_path = Path(app.app_root)
        if raw_path.is_absolute():
            return raw_path.resolve()
        base_candidate = (
            Path(self._resolver.get_base_path()) / raw_path
        ).resolve()
        if base_candidate.exists():
            return base_candidate
        return (
            Path(self._resolver.get_path("apps")) / raw_path
        ).resolve()

    def _portable_path(self, path: Path) -> str:
        resolved = path.resolve()
        try:
            return resolved.relative_to(
                Path(self._resolver.get_base_path()).resolve()
            ).as_posix()
        except ValueError:
            return str(resolved)

    def get_installed_apps(self) -> List[App]:
        """
        Get list of installed apps.
        
        Returns:
            List[App]: List of installed apps
        """
        return self._registry.get_installed_apps()

    def get_app(self, app_id: str) -> Optional[App]:
        """
        Get a specific app by ID.
        
        Args:
            app_id: App identifier
            
        Returns:
            Optional[App]: App instance or None if not found
        """
        try:
            return self._registry.get_app(app_id)
        except KeyError:
            return None

    def get_running_apps(self) -> List[App]:
        """
        Get list of currently running apps.
        
        Returns:
            List[App]: List of running apps
        """
        self.refresh_process_states()
        return self._registry.get_running_apps()

    def install_app(self, package_path: str | Path) -> App:
        """Validate and transactionally install an AVDeck app package."""
        package = validate_app_package(package_path)
        manifest = package.manifest
        app_id = manifest["appId"]
        target_path = self._resolve_install_path(app_id)
        apps_path = target_path.parent
        apps_path.mkdir(parents=True, exist_ok=True)

        if target_path.exists():
            raise AppPackageError(f"App is already installed: {app_id}")

        staging_path = Path(
            tempfile.mkdtemp(prefix=f".{app_id}-staging-", dir=apps_path)
        )
        installed = False
        shortcut_record = None

        try:
            extract_validated_app_package(package, staging_path)
            config_path = staging_path / manifest["configFile"]
            try:
                with config_path.open(encoding="utf-8-sig") as config_file:
                    config = json.load(config_file)
            except (OSError, json.JSONDecodeError) as exc:
                raise AppPackageError(
                    f"Could not load packaged app config: {exc}"
                ) from exc

            if not isinstance(config, dict):
                raise AppPackageError("Packaged app config must be a JSON object")
            if config.get("appId") != app_id:
                raise AppPackageError(
                    "Packaged app config appId does not match the manifest"
                )
            if config.get("version") != manifest["version"]:
                raise AppPackageError(
                    "Packaged app config version does not match the manifest"
                )

            config["installed"] = True
            config["entryPoint"] = manifest["entryPoint"]
            if "handoff" in manifest:
                if (
                    "handoff" in config
                    and config["handoff"] != manifest["handoff"]
                ):
                    raise AppPackageError(
                        "Packaged app handoff config does not match the manifest"
                    )
                config["handoff"] = manifest["handoff"]
            if "shortcut" in manifest:
                if (
                    "shortcut" in config
                    and config["shortcut"] != manifest["shortcut"]
                ):
                    raise AppPackageError(
                        "Packaged app shortcut config does not match the manifest"
                    )
                config["shortcut"] = manifest["shortcut"]
            config.setdefault("paths", {})
            config["paths"]["appRoot"] = self._portable_path(target_path)
            config["paths"]["configFile"] = (
                f"{self._portable_path(target_path)}/{manifest['configFile']}"
            )
            config["paths"]["dataDir"] = f"shared/data/projects/{app_id}"
            if not self._config_manager.validate_config(config, "app"):
                raise AppPackageError("Packaged app config failed validation")

            with config_path.open("w", encoding="utf-8") as config_file:
                json.dump(config, config_file, indent=2, ensure_ascii=False)

            package_digest = hashlib.sha256()
            with package.archive_path.open("rb") as package_file:
                while chunk := package_file.read(1024 * 1024):
                    package_digest.update(chunk)
            install_metadata = {
                "schemaVersion": 1,
                "managedBy": "AVDeck",
                "appId": app_id,
                "version": manifest["version"],
                "installedAt": datetime.now(timezone.utc).isoformat(),
                "packageSha256": package_digest.hexdigest(),
                "manifest": manifest,
            }
            (staging_path / ".avdeck-install.json").write_text(
                json.dumps(install_metadata, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

            staging_path.rename(target_path)
            installed = True

            app = App.from_config(app_id, config)
            if app.shortcut:
                try:
                    shortcut_record = self._shortcut_manager.create(
                        app, target_path
                    )
                except WindowsShortcutError:
                    if shortcut_record is not None:
                        self._shortcut_manager.remove(shortcut_record)
                    raise
                if shortcut_record is not None:
                    install_metadata["shortcut"] = shortcut_record.as_dict()
                    (target_path / ".avdeck-install.json").write_text(
                        json.dumps(
                            install_metadata, indent=2, ensure_ascii=False
                        ),
                        encoding="utf-8",
                    )
            self._registry.add_app(app)
            logger.info("Installed app %s version %s", app_id, app.version)
            return app
        except Exception:
            if shortcut_record is not None:
                self._shortcut_manager.remove(shortcut_record)
            if installed and target_path.exists():
                shutil.rmtree(target_path)
            raise
        finally:
            if staging_path.exists():
                shutil.rmtree(staging_path)

    def uninstall_app(self, app_id: str) -> bool:
        """Remove an AVDeck-managed app while preserving shared user data."""
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,49}", app_id):
            raise AppUninstallError(f"Invalid app ID: {app_id!r}")

        if self.is_app_running(app_id):
            raise AppUninstallError(
                f"Close {app_id} before attempting to uninstall it"
            )

        app = self.get_app(app_id)
        if app is None:
            raise AppUninstallError(f"App is not installed: {app_id}")

        app_path = self._resolve_app_root(app)
        apps_path = app_path.parent
        metadata_path = app_path / ".avdeck-install.json"

        try:
            with metadata_path.open(encoding="utf-8-sig") as metadata_file:
                metadata = json.load(metadata_file)
        except (OSError, json.JSONDecodeError) as exc:
            raise AppUninstallError(
                f"{app_id} is not recognized as an AVDeck-managed install"
            ) from exc

        if (
            not isinstance(metadata, dict)
            or metadata.get("schemaVersion") != 1
            or metadata.get("managedBy") != "AVDeck"
            or metadata.get("appId") != app_id
        ):
            raise AppUninstallError(
                f"{app_id} has invalid AVDeck installation metadata"
            )

        uninstalling_path = apps_path / (
            f".{app_id}-uninstalling-{os.getpid()}"
        )
        if uninstalling_path.exists():
            raise AppUninstallError(
                f"Another uninstall appears to be in progress for {app_id}"
            )

        try:
            app_path.rename(uninstalling_path)
        except OSError as exc:
            raise AppUninstallError(
                f"Could not prepare {app_id} for uninstall: {exc}"
            ) from exc

        shortcut_record = metadata.get("shortcut")
        try:
            if shortcut_record:
                self._shortcut_manager.remove(shortcut_record)
            shutil.rmtree(uninstalling_path)
        except (OSError, WindowsShortcutError) as exc:
            try:
                uninstalling_path.rename(app_path)
                if shortcut_record and app.shortcut:
                    self._shortcut_manager.create(app, app_path)
            except (OSError, WindowsShortcutError) as restore_exc:
                raise AppUninstallError(
                    f"Uninstall failed and {app_id} could not be restored: "
                    f"{restore_exc}"
                ) from exc
            raise AppUninstallError(f"Could not uninstall {app_id}: {exc}") from exc

        self._config_manager.clear_cache(f"app:{app_id}")
        self._registry.remove_app(app_id)
        logger.info("Uninstalled app %s while preserving shared data", app_id)
        return True

    def update_app(self, app_id: str, package_path: str | Path) -> App:
        """Replace an installed app with a newer validated package."""
        if self.is_app_running(app_id):
            raise AppUpdateError(f"Close {app_id} before updating it")

        current_app = self.get_app(app_id)
        if current_app is None:
            raise AppUpdateError(f"App is not installed: {app_id}")

        incoming = validate_app_package(package_path)
        if incoming.manifest["appId"] != app_id:
            raise AppUpdateError(
                f"Package is for {incoming.manifest['appId']!r}, not {app_id!r}"
            )

        incoming_version = _parse_version(incoming.manifest["version"])
        if incoming_version <= _parse_version(current_app.version):
            raise AppUpdateError(
                f"Update version {incoming.manifest['version']} is not newer "
                f"than installed version {current_app.version}"
            )

        app_path = self._resolve_app_root(current_app)
        apps_path = app_path.parent
        metadata_path = app_path / ".avdeck-install.json"
        try:
            with metadata_path.open(encoding="utf-8-sig") as metadata_file:
                metadata = json.load(metadata_file)
        except (OSError, json.JSONDecodeError) as exc:
            raise AppUpdateError(
                f"{app_id} is not recognized as an AVDeck-managed install"
            ) from exc

        if (
            not isinstance(metadata, dict)
            or metadata.get("schemaVersion") != 1
            or metadata.get("managedBy") != "AVDeck"
            or metadata.get("appId") != app_id
        ):
            raise AppUpdateError(
                f"{app_id} has invalid AVDeck installation metadata"
            )

        config_path = app_path / "config.json"
        try:
            with config_path.open(encoding="utf-8-sig") as config_file:
                previous_config = json.load(config_file)
        except (OSError, json.JSONDecodeError) as exc:
            raise AppUpdateError(
                f"Could not read installed app configuration: {exc}"
            ) from exc

        backup_path = apps_path / f".{app_id}-backup-{uuid4().hex}"
        app_path.rename(backup_path)
        update_committed = False

        try:
            installed_app = self.install_app(package_path)
            installed_config_path = app_path / "config.json"
            with installed_config_path.open(
                encoding="utf-8-sig"
            ) as config_file:
                installed_config = json.load(config_file)

            installed_config["settings"] = _merge_compatible_settings(
                installed_config.get("settings", {}),
                previous_config.get("settings", {}),
            )
            if not self._config_manager.validate_config(
                installed_config, "app"
            ):
                raise AppUpdateError("Updated app config failed validation")

            with installed_config_path.open(
                "w", encoding="utf-8"
            ) as config_file:
                json.dump(
                    installed_config,
                    config_file,
                    indent=2,
                    ensure_ascii=False,
                )

            self._config_manager.clear_cache(f"app:{app_id}")
            installed_app = App.from_config(app_id, installed_config)
            self._registry.add_app(installed_app)
            update_committed = True
            logger.info(
                "Updated app %s from %s to %s",
                app_id,
                current_app.version,
                installed_app.version,
            )
            return installed_app
        except Exception as exc:
            try:
                if app_path.exists():
                    shutil.rmtree(app_path)
                if backup_path.exists():
                    backup_path.rename(app_path)
                    if current_app.shortcut:
                        self._shortcut_manager.create(current_app, app_path)
                self._registry.add_app(current_app)
                self._config_manager.clear_cache(f"app:{app_id}")
            except (OSError, WindowsShortcutError) as restore_exc:
                raise AppUpdateError(
                    f"Update failed and the previous {app_id} version could "
                    f"not be restored: {restore_exc}"
                ) from exc
            if isinstance(exc, (AppPackageError, AppUpdateError)):
                raise
            raise AppUpdateError(f"Could not update {app_id}: {exc}") from exc
        finally:
            if update_committed:
                try:
                    shutil.rmtree(backup_path)
                except OSError:
                    logger.warning(
                        "Updated %s but could not remove backup %s",
                        app_id,
                        backup_path,
                    )

    def is_app_running(self, app_id: str) -> bool:
        """
        Check if an app is currently running.
        
        Args:
            app_id: App identifier
            
        Returns:
            bool: True if running
        """
        self.refresh_process_states(app_id)
        return app_id in self._running_processes

    def refresh_process_states(self, app_id: str | None = None) -> None:
        """Reconcile registry status with externally launched app processes."""
        tracked = (
            [app_id]
            if app_id is not None and app_id in self._running_processes
            else list(self._running_processes)
        )
        for tracked_id in tracked:
            process = self._running_processes.get(tracked_id)
            if process is None:
                continue

            exit_code = process.poll()
            if exit_code is None:
                continue

            del self._running_processes[tracked_id]
            app = self.get_app(tracked_id)
            if app is None:
                continue

            app.process_id = -1
            if exit_code == 0:
                app.status = AppStatus.IDLE
                logger.info("App exited: %s", tracked_id)
            else:
                app.status = AppStatus.ERROR
                logger.warning(
                    "App %s exited with code %d", tracked_id, exit_code
                )

    def launch_app(
        self, app_id: str, arguments: list[str] | None = None
    ) -> bool:
        """
        Launch an app as subprocess.
        
        Args:
            app_id: App identifier
            
        Returns:
            bool: True if launch successful
        """
        self.last_launch_error = None
        app = self.get_app(app_id)
        if not app:
            self.last_launch_error = f"App not found: {app_id}"
            logger.error(self.last_launch_error)
            return False

        if self.is_app_running(app_id):
            self.last_launch_error = f"{app.name} is already running."
            logger.warning(self.last_launch_error)
            return False

        self.refresh_process_states()
        running_count = len(self._running_processes)
        max_concurrent_apps = self.max_concurrent_apps
        if running_count >= max_concurrent_apps:
            self.last_launch_error = (
                f"AVDeck is already running {running_count} app"
                f"{'s' if running_count != 1 else ''}. "
                f"The configured limit is {max_concurrent_apps}. "
                "Close an app before opening another."
            )
            logger.warning(self.last_launch_error)
            return False

        try:
            # Update status
            app.status = AppStatus.LAUNCHING

            # Build path to app entry point
            app_root = self._resolve_app_root(app)

            entry_point = app_root / (app.entry_point or "src/main.py")
            if not entry_point.exists():
                self.last_launch_error = (
                    f"The entry point for {app.name} is missing."
                )
                logger.error(self.last_launch_error)
                app.status = AppStatus.ERROR
                return False

            # Set up environment with AVDECK_HOME
            env = os.environ.copy()
            env['AVDECK_HOME'] = self._resolver.get_base_path()
            env['AVDECK_APP_ID'] = app_id
            try:
                ai_config = self._config_manager.load_config("ai")
                env["AVDECK_AI_HOST"] = str(ai_config["broker"]["host"])
                env["AVDECK_AI_PORT"] = str(ai_config["broker"]["port"])
            except (AttributeError, IndexError, KeyError, TypeError, ValueError):
                logger.debug(
                    "Optional AI broker settings are unavailable for %s",
                    app_id,
                )

            # Launch app
            logger.info(f"Launching app: {app_id}")
            if entry_point.suffix.lower() == ".py":
                command = [sys.executable, str(entry_point)]
            else:
                command = [str(entry_point)]

            process = subprocess.Popen(
                command + list(arguments or []),
                cwd=str(app_root),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )

            # Store process reference
            self._running_processes[app_id] = process
            app.process_id = process.pid
            app.status = AppStatus.RUNNING

            logger.info(f"App launched: {app_id} (PID: {process.pid})")
            return True

        except Exception as e:
            self.last_launch_error = (
                f"{app.name} could not be started: {e}"
            )
            logger.error(self.last_launch_error)
            app.status = AppStatus.ERROR
            return False

    @property
    def max_concurrent_apps(self) -> int:
        """Return the configured Hub-managed app launch limit."""
        try:
            value = int(
                self._config_manager.load_config("hub")
                .get("performance", {})
                .get("maxConcurrentApps", 2)
            )
        except (TypeError, ValueError):
            value = 2
        return min(5, max(1, value))

    def close_app(self, app_id: str, timeout: int = 5) -> bool:
        """
        Close a running app.
        
        Args:
            app_id: App identifier
            timeout: Seconds to wait before force kill
            
        Returns:
            bool: True if closed successfully
        """
        if not self.is_app_running(app_id):
            logger.warning(f"App not running: {app_id}")
            return False

        app = self.get_app(app_id)
        if app:
            app.status = AppStatus.CLOSING

        try:
            process = self._running_processes[app_id]
            
            # Graceful shutdown
            logger.info(f"Closing app: {app_id}")
            process.terminate()
            
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                logger.warning(f"App {app_id} did not close gracefully, force killing")
                process.kill()
                process.wait()

            # Remove from tracking
            del self._running_processes[app_id]
            if app:
                app.status = AppStatus.IDLE
                app.process_id = -1

            logger.info(f"App closed: {app_id}")
            return True

        except Exception as e:
            logger.error(f"Failed to close app {app_id}: {e}")
            if app:
                app.status = AppStatus.ERROR
            return False

    def close_all_apps(self, timeout: int = 5) -> None:
        """
        Close all running apps.
        
        Args:
            timeout: Seconds to wait before force kill
        """
        running_app_ids = list(self._running_processes.keys())
        for app_id in running_app_ids:
            self.close_app(app_id, timeout=timeout)

    def get_app_registry(self) -> AppRegistry:
        """
        Get the app registry (for direct access if needed).
        
        Returns:
            AppRegistry: The app registry
        """
        return self._registry

    def __repr__(self) -> str:
        installed = len(self._registry.get_installed_apps())
        running = len(self._registry.get_running_apps())
        return f"AppManager({installed} installed, {running} running)"


# Global singleton
_app_manager = None


def get_app_manager() -> AppManager:
    """
    Get or create the global AppManager instance.
    
    Returns:
        AppManager: Singleton instance
    """
    global _app_manager
    if _app_manager is None:
        _app_manager = AppManager()
    return _app_manager
