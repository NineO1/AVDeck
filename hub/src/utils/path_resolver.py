"""
Path Resolver Module

Provides portable, relative path management for AVDeck Hub.
Discovers runtime location and builds all paths relative to base directory.
No hardcoded paths - works anywhere on user's system.
"""

import sys
from pathlib import Path
from typing import Dict, Optional


class PathResolver:
    """
    Manages all file system paths for AVDeck Hub.
    Ensures portability by using relative paths from executable location.
    """

    # Singleton instance
    _instance: Optional['PathResolver'] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(PathResolver, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self._base_path = self._discover_base_path()
        self._paths = self._build_paths()
        self._initialized = True

    @staticmethod
    def _discover_base_path() -> Path:
        """
        Discover the base AVDeck directory by traversing up from current file.
        
        Returns:
            Path: Absolute path to AVDeck root directory
            
        Raises:
            RuntimeError: If AVDeck root cannot be found
        """
        if getattr(sys, "frozen", False):
            executable_root = Path(sys.executable).resolve().parent
            if (executable_root / "hub").exists() and (
                executable_root / "shared"
            ).exists():
                return executable_root

        current_file = Path(__file__).resolve()
        
        # Navigate up: utils -> src -> hub -> AVDeck (root)
        # Current: I:\AVDeck\hub\src\utils\path_resolver.py
        # We need: I:\AVDeck\
        potential_root = current_file.parent.parent.parent.parent
        
        if (potential_root / 'hub').exists() and (potential_root / 'shared').exists():
            return potential_root
        
        # Fallback: search up the directory tree for VERSION file
        search_path = current_file.parent
        for _ in range(10):  # Search up to 10 levels
            if (search_path / 'VERSION').exists():
                return search_path
            search_path = search_path.parent
        
        raise RuntimeError(
            f"Could not find AVDeck root directory starting from {current_file}. "
            "Ensure the project structure is intact."
        )

    def _build_paths(self) -> Dict[str, str]:
        """
        Build dictionary of all required paths.
        
        Returns:
            Dict[str, str]: Mapping of path names to absolute paths
        """
        paths = {
            'base': str(self._base_path),
            'hub': str(self._base_path / 'hub'),
            'hub_src': str(self._base_path / 'hub' / 'src'),
            'config': str(self._base_path / 'hub' / 'src' / 'config'),
            'config_schema': str(self._base_path / 'hub' / 'src' / 'config' / 'schema'),
            'apps': str(self._base_path / 'apps'),
            'shared': str(self._base_path / 'shared'),
            'data': str(self._base_path / 'shared' / 'data'),
            'projects': str(self._base_path / 'shared' / 'data' / 'projects'),
            'cache': str(self._base_path / 'shared' / 'data' / 'cache'),
            'exports': str(self._base_path / 'shared' / 'data' / 'exports'),
            'logs': str(self._base_path / 'shared' / 'data' / 'logs'),
            'resources': str(self._base_path / 'shared' / 'resources'),
            'icons': str(self._base_path / 'shared' / 'resources' / 'icons'),
            'fonts': str(self._base_path / 'shared' / 'resources' / 'fonts'),
            'media': str(self._base_path / 'shared' / 'resources' / 'media'),
            'assets': str(self._base_path / 'shared' / 'resources' / 'assets'),
            'templates': str(self._base_path / 'shared' / 'templates'),
        }
        return paths

    def get_base_path(self) -> str:
        """
        Get the base AVDeck directory path.
        
        Returns:
            str: Absolute path to AVDeck root
        """
        return self._paths['base']

    def get_path(self, key: str) -> str:
        """
        Get a specific path by key.
        
        Args:
            key: Path key (e.g., 'projects', 'logs', 'config')
            
        Returns:
            str: Absolute path for the requested key
            
        Raises:
            KeyError: If path key does not exist
        """
        if key not in self._paths:
            available_keys = ', '.join(sorted(self._paths.keys()))
            raise KeyError(
                f"Path key '{key}' not found. "
                f"Available keys: {available_keys}"
            )
        return self._paths[key]

    def get_all_paths(self) -> Dict[str, str]:
        """
        Get all configured paths.
        
        Returns:
            Dict[str, str]: Complete mapping of all paths
        """
        return self._paths.copy()

    def ensure_path_exists(self, key: str) -> str:
        """
        Ensure a directory exists, creating it if necessary.
        
        Args:
            key: Path key to ensure
            
        Returns:
            str: Absolute path that now exists
            
        Raises:
            KeyError: If path key does not exist
            OSError: If directory cannot be created
        """
        path_str = self.get_path(key)
        path = Path(path_str)
        
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise OSError(f"Failed to create directory {path_str}: {e}")
        
        return path_str

    def join_path(self, base_key: str, *parts: str) -> str:
        """
        Join a base path with additional path components.
        
        Args:
            base_key: Base path key
            *parts: Additional path components
            
        Returns:
            str: Joined absolute path
            
        Example:
            resolver.join_path('projects', 'my_project', 'audio.wav')
        """
        base = Path(self.get_path(base_key))
        return str(base.joinpath(*parts))

    def is_inside_base(self, check_path: str) -> bool:
        """
        Check if a path is inside the AVDeck base directory.
        
        Args:
            check_path: Path to check
            
        Returns:
            bool: True if path is inside base directory
        """
        try:
            Path(check_path).relative_to(self._base_path)
            return True
        except ValueError:
            return False

    def __repr__(self) -> str:
        return f"PathResolver(base='{self.get_base_path()}')"


# Global singleton instance for convenient access
_resolver = None


def get_resolver() -> PathResolver:
    """
    Get or create the global PathResolver instance.
    
    Returns:
        PathResolver: Singleton instance
    """
    global _resolver
    if _resolver is None:
        _resolver = PathResolver()
    return _resolver
