"""
App Registry Module

Defines App metadata class and registry for tracking installed apps.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any
from enum import Enum


class AppStatus(Enum):
    """App execution status"""
    IDLE = "idle"
    RUNNING = "running"
    ERROR = "error"
    LAUNCHING = "launching"
    CLOSING = "closing"


@dataclass
class App:
    """
    Represents a single AVDeck app.
    Contains metadata and runtime status.
    """
    appId: str
    name: str
    version: str
    description: str = ""
    installed: bool = True
    status: AppStatus = field(default=AppStatus.IDLE)
    
    # Configuration paths
    app_root: str = ""
    config_file: str = ""
    data_dir: str = ""
    entry_point: str = ""
    handoff: Dict[str, Any] = field(default_factory=dict)
    shortcut: Dict[str, Any] = field(default_factory=dict)
    
    # Process management
    process_id: int = -1
    
    # Capabilities for inter-app communication
    accepts_from: List[str] = field(default_factory=list)
    output_types: List[str] = field(default_factory=list)
    
    # Custom metadata from app config
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization"""
        return {
            'appId': self.appId,
            'name': self.name,
            'version': self.version,
            'description': self.description,
            'installed': self.installed,
            'status': self.status.value,
            'app_root': self.app_root,
            'config_file': self.config_file,
            'data_dir': self.data_dir,
            'entry_point': self.entry_point,
            'handoff': self.handoff,
            'shortcut': self.shortcut,
            'process_id': self.process_id,
            'accepts_from': self.accepts_from,
            'output_types': self.output_types,
            'metadata': self.metadata
        }

    @staticmethod
    def from_config(app_id: str, config: Dict[str, Any]) -> 'App':
        """
        Create App instance from config dictionary.
        
        Args:
            app_id: App identifier
            config: App configuration dictionary
            
        Returns:
            App: New App instance
        """
        capabilities = config.get('capabilities', {})
        
        return App(
            appId=app_id,
            name=config.get('name', app_id),
            version=config.get('version', '0.0.0'),
            description=config.get('description', ''),
            installed=config.get('installed', True),
            app_root=config.get('paths', {}).get('appRoot', ''),
            config_file=config.get('paths', {}).get('configFile', ''),
            data_dir=config.get('paths', {}).get('dataDir', ''),
            entry_point=config.get('entryPoint', ''),
            handoff=config.get('handoff', {}),
            shortcut=config.get('shortcut', {}),
            accepts_from=capabilities.get('acceptsFrom', []),
            output_types=capabilities.get('outputTypes', []),
            metadata=config.get('settings', {})
        )


class AppRegistry:
    """
    Maintains registry of installed and available apps.
    """

    def __init__(self):
        self._apps: Dict[str, App] = {}

    def add_app(self, app: App) -> None:
        """
        Add or update an app in registry.
        
        Args:
            app: App instance to add
        """
        self._apps[app.appId] = app

    def remove_app(self, app_id: str) -> bool:
        """
        Remove an app from registry.
        
        Args:
            app_id: App identifier
            
        Returns:
            bool: True if removed, False if not found
        """
        if app_id in self._apps:
            del self._apps[app_id]
            return True
        return False

    def get_app(self, app_id: str) -> App:
        """
        Get an app by ID.
        
        Args:
            app_id: App identifier
            
        Returns:
            App: App instance
            
        Raises:
            KeyError: If app not found
        """
        if app_id not in self._apps:
            raise KeyError(f"App not found: {app_id}")
        return self._apps[app_id]

    def get_all_apps(self) -> List[App]:
        """
        Get all apps in registry.
        
        Returns:
            List[App]: List of all apps
        """
        return list(self._apps.values())

    def get_installed_apps(self) -> List[App]:
        """
        Get only installed apps.
        
        Returns:
            List[App]: List of installed apps
        """
        return [app for app in self._apps.values() if app.installed]

    def get_running_apps(self) -> List[App]:
        """
        Get currently running apps.
        
        Returns:
            List[App]: List of running apps
        """
        return [app for app in self._apps.values() if app.status == AppStatus.RUNNING]

    def app_exists(self, app_id: str) -> bool:
        """
        Check if app exists in registry.
        
        Args:
            app_id: App identifier
            
        Returns:
            bool: True if exists
        """
        return app_id in self._apps

    def clear(self) -> None:
        """Clear all apps from registry."""
        self._apps.clear()

    def __len__(self) -> int:
        return len(self._apps)

    def __repr__(self) -> str:
        return f"AppRegistry({len(self._apps)} apps)"
