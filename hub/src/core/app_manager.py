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
from pathlib import Path
from typing import Dict, List, Optional

from .app_package import (
    AppPackageError,
    extract_validated_app_package,
    validate_app_package,
)
from .app_registry import App, AppRegistry, AppStatus
from .config_manager import get_config_manager
from ..utils.logger import get_logger
from ..utils.path_resolver import get_resolver

logger = get_logger(__name__)


class AppUninstallError(ValueError):
    """Raised when AVDeck cannot safely uninstall an app."""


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

        # Discover installed apps
        self._discover_apps()
        self._initialized = True
        logger.info(f"AppManager initialized with {len(self._registry)} apps")

    def _discover_apps(self) -> None:
        """
        Discover all installed apps in apps/ folder.
        Loads each app's config and adds to registry.
        """
        apps_dir = Path(self._resolver.get_path('apps'))

        if not apps_dir.exists():
            logger.warning(f"Apps directory not found: {apps_dir}")
            return

        discovered_count = 0
        for app_folder in apps_dir.iterdir():
            if not app_folder.is_dir():
                continue

            app_id = app_folder.name
            config_file = app_folder / 'config.json'

            if not config_file.exists():
                logger.debug(f"No config.json found for {app_id}, skipping")
                continue

            try:
                # Load app config using ConfigManager
                config = self._config_manager.load_config(f'app:{app_id}')
                
                # Create App instance from config
                app = App.from_config(app_id, config)
                
                # Add to registry
                self._registry.add_app(app)
                discovered_count += 1
                logger.info(f"Discovered app: {app.name} (v{app.version})")

            except Exception as e:
                logger.error(f"Failed to load app {app_id}: {e}")

        logger.info(f"App discovery complete: {discovered_count} apps found")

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
        return self._registry.get_running_apps()

    def install_app(self, package_path: str | Path) -> App:
        """Validate and transactionally install an AVDeck app package."""
        package = validate_app_package(package_path)
        manifest = package.manifest
        app_id = manifest["appId"]
        apps_path = Path(self._resolver.get_path("apps")).resolve()
        apps_path.mkdir(parents=True, exist_ok=True)
        target_path = apps_path / app_id

        if target_path.exists():
            raise AppPackageError(f"App is already installed: {app_id}")

        staging_path = Path(
            tempfile.mkdtemp(prefix=f".{app_id}-staging-", dir=apps_path)
        )
        installed = False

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
            config.setdefault("paths", {})
            config["paths"]["appRoot"] = app_id
            config["paths"]["configFile"] = (
                f"apps/{app_id}/{manifest['configFile']}"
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
            self._registry.add_app(app)
            logger.info("Installed app %s version %s", app_id, app.version)
            return app
        except Exception:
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

        apps_path = Path(self._resolver.get_path("apps")).resolve()
        app_path = apps_path / app_id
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

        try:
            shutil.rmtree(uninstalling_path)
        except OSError as exc:
            try:
                uninstalling_path.rename(app_path)
            except OSError as restore_exc:
                raise AppUninstallError(
                    f"Uninstall failed and {app_id} could not be restored: "
                    f"{restore_exc}"
                ) from exc
            raise AppUninstallError(f"Could not uninstall {app_id}: {exc}") from exc

        self._config_manager.clear_cache(f"app:{app_id}")
        self._registry.remove_app(app_id)
        logger.info("Uninstalled app %s while preserving shared data", app_id)
        return True

    def is_app_running(self, app_id: str) -> bool:
        """
        Check if an app is currently running.
        
        Args:
            app_id: App identifier
            
        Returns:
            bool: True if running
        """
        return app_id in self._running_processes

    def launch_app(self, app_id: str) -> bool:
        """
        Launch an app as subprocess.
        
        Args:
            app_id: App identifier
            
        Returns:
            bool: True if launch successful
        """
        app = self.get_app(app_id)
        if not app:
            logger.error(f"App not found: {app_id}")
            return False

        if self.is_app_running(app_id):
            logger.warning(f"App already running: {app_id}")
            return False

        try:
            # Update status
            app.status = AppStatus.LAUNCHING

            # Build path to app entry point
            app_root = Path(app.app_root)
            if not app_root.is_absolute():
                app_root = Path(self._resolver.get_path('apps')) / app_root

            entry_point = app_root / (app.entry_point or "src/main.py")
            if not entry_point.exists():
                logger.error(f"Entry point not found for {app_id}")
                app.status = AppStatus.ERROR
                return False

            # Set up environment with AVDECK_HOME
            env = os.environ.copy()
            env['AVDECK_HOME'] = self._resolver.get_base_path()
            env['AVDECK_APP_ID'] = app_id

            # Launch app
            logger.info(f"Launching app: {app_id}")
            if entry_point.suffix.lower() == ".py":
                command = [sys.executable, str(entry_point)]
            else:
                command = [str(entry_point)]

            process = subprocess.Popen(
                command,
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
            logger.error(f"Failed to launch app {app_id}: {e}")
            app.status = AppStatus.ERROR
            return False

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
