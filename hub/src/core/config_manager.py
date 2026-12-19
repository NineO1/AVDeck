"""
Config Manager Module

Handles loading, validating, and saving JSON configuration files.
Uses JSON schemas for validation and portable paths from PathResolver.
"""

import json
from pathlib import Path
from typing import Dict, Any, Optional

from ..utils.logger import get_logger
from ..utils.path_resolver import get_resolver

try:
    import jsonschema
except ImportError:
    jsonschema = None

logger = get_logger(__name__)


class ConfigManager:
    """
    Manages AVDeck configuration files.
    Loads, validates, and saves JSON configs with schema validation.
    """

    # Singleton instance
    _instance: Optional['ConfigManager'] = None

    # Cache configuration (60-second TTL)
    _config_cache: Dict[str, tuple] = {}
    _cache_ttl = 60

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(ConfigManager, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self._resolver = get_resolver()
        self._schemas = self._load_schemas()
        self._initialized = True
        logger.info("ConfigManager initialized")

    def _load_schemas(self) -> Dict[str, Dict]:
        """
        Load JSON validation schemas.
        
        Returns:
            Dict[str, Dict]: Mapping of schema names to schema objects
        """
        schemas = {}
        schema_dir = Path(self._resolver.get_path('config_schema'))

        schema_files = {
            'hub': 'hub_schema.json',
            'theme': 'theme_schema.json',
            'updates': 'updates_schema.json',
            'catalog': 'app_catalog_schema.json',
            'ai': 'ai_schema.json',
            'app': 'app_schema.json'
        }

        for schema_name, filename in schema_files.items():
            schema_path = schema_dir / filename
            try:
                with open(str(schema_path), 'r', encoding='utf-8-sig') as f:
                    schemas[schema_name] = json.load(f)
                logger.debug(f"Loaded schema: {schema_name}")
            except (FileNotFoundError, json.JSONDecodeError) as e:
                logger.warning(f"Failed to load schema {schema_name}: {e}")
                schemas[schema_name] = {}

        return schemas

    def _get_config_path(self, config_name: str) -> Path:
        """
        Get the file path for a configuration.
        
        Args:
            config_name: Config name (e.g., 'hub', 'theme', 'app:captiona')
            
        Returns:
            Path: Absolute path to config file
        """
        config_dir = Path(self._resolver.get_path('config'))

        if config_name == 'hub':
            return config_dir / 'hub.json'
        elif config_name == 'theme':
            return config_dir / 'theme.json'
        elif config_name == 'updates':
            return config_dir / 'updates.json'
        elif config_name == 'catalog':
            return config_dir / 'app_catalog.json'
        elif config_name == 'ai':
            return config_dir / 'ai.json'
        elif config_name.startswith('app:'):
            app_id = config_name.split(':', 1)[1]
            hub_config = self.load_config('hub')
            raw_path = (
                hub_config.get('apps', {})
                .get('installPaths', {})
                .get(app_id, f'apps/{app_id}')
            )
            app_path = Path(raw_path)
            if not app_path.is_absolute():
                app_path = Path(self._resolver.get_base_path()) / app_path
            return app_path / 'config.json'
        else:
            raise ValueError(f"Unknown config type: {config_name}")

    def _validate_config(self, config_data: Dict, schema_name: str) -> bool:
        """
        Validate configuration against schema.
        
        Args:
            config_data: Configuration dictionary
            schema_name: Schema name to validate against
            
        Returns:
            bool: True if valid, False otherwise
        """
        if not jsonschema or schema_name not in self._schemas:
            logger.warning(f"Schema validation skipped for {schema_name}")
            return True

        try:
            jsonschema.validate(instance=config_data, schema=self._schemas[schema_name])
            return True
        except jsonschema.ValidationError as e:
            logger.error(f"Config validation failed for {schema_name}: {e.message}")
            return False
        except jsonschema.SchemaError as e:
            logger.error(f"Schema error for {schema_name}: {e.message}")
            return False

    def validate_config(
        self, config_data: Dict[str, Any], config_name: str
    ) -> bool:
        """Validate configuration data without loading or saving a file."""
        return self._validate_config(
            config_data, self._get_schema_name(config_name)
        )

    def load_config(self, config_name: str) -> Dict[str, Any]:
        """
        Load a configuration file.
        
        Args:
            config_name: Config name (e.g., 'hub', 'theme', 'app:captiona')
            
        Returns:
            Dict[str, Any]: Loaded configuration
            
        Raises:
            ValueError: If config_name is invalid
        """
        import time

        # Check cache
        if config_name in self._config_cache:
            cached_data, timestamp = self._config_cache[config_name]
            if time.time() - timestamp < self._cache_ttl:
                logger.debug(f"Loaded {config_name} from cache")
                return cached_data.copy()

        config_path = self._get_config_path(config_name)

        try:
            with open(str(config_path), 'r', encoding='utf-8-sig') as f:
                config_data = json.load(f)

            # Validate
            schema_name = self._get_schema_name(config_name)
            if not self._validate_config(config_data, schema_name):
                logger.warning(f"Config {config_name} failed validation, using anyway")

            # Cache
            import time
            self._config_cache[config_name] = (config_data.copy(), time.time())

            logger.debug(f"Loaded config: {config_name} from {config_path}")
            return config_data

        except FileNotFoundError:
            logger.error(f"Config file not found: {config_path}")
            return self._get_default_config(config_name)
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in config {config_name}: {e}")
            return self._get_default_config(config_name)

    def save_config(self, config_name: str, config_data: Dict[str, Any]) -> bool:
        """
        Save a configuration file.
        
        Args:
            config_name: Config name (e.g., 'hub', 'theme')
            config_data: Configuration dictionary to save
            
        Returns:
            bool: True if saved successfully, False otherwise
        """
        config_path = self._get_config_path(config_name)

        try:
            # Validate before saving
            schema_name = self._get_schema_name(config_name)
            if not self._validate_config(config_data, schema_name):
                logger.warning(f"Config {config_name} failed validation but saving anyway")

            # Ensure directory exists
            config_path.parent.mkdir(parents=True, exist_ok=True)

            # Write with pretty formatting
            with open(str(config_path), 'w', encoding='utf-8') as f:
                json.dump(config_data, f, indent=2, ensure_ascii=False)

            # Update cache
            import time
            self._config_cache[config_name] = (config_data.copy(), time.time())

            logger.info(f"Saved config: {config_name}")
            return True

        except (OSError, IOError) as e:
            logger.error(f"Failed to save config {config_name}: {e}")
            return False

    def _get_default_config(self, config_name: str) -> Dict[str, Any]:
        """
        Get default configuration for a config type.
        
        Args:
            config_name: Config name
            
        Returns:
            Dict[str, Any]: Default configuration
        """
        defaults = {
            'hub': {
                'version': '1.0.0',
                'hub': {'name': 'AVDeck', 'theme': 'dark', 'language': 'en', 'performanceMode': 'balanced'},
                'ui': {'windowWidth': 1060, 'windowHeight': 660, 'appCardSize': 'medium', 'showConsole': False},
                'paths': {'projectsDir': 'shared/data/projects', 'cacheDir': 'shared/data/cache', 'exportsDir': 'shared/data/exports', 'logsDir': 'shared/data/logs'},
                'performance': {'maxConcurrentApps': 2, 'cacheCleanupIntervalHours': 24, 'logRetentionDays': 30},
                'integration': {'handoff': {'host': '127.0.0.1', 'port': 43000, 'timeoutSeconds': 5}},
                'apps': {
                    'autoUpdate': False,
                    'installDir': 'apps',
                    'installPaths': {
                        'captiona': 'apps/captiona',
                        'transcod': 'apps/transcod',
                        'isola': 'apps/isola',
                        'siphon': 'apps/siphon',
                        'midia': 'apps/midia'
                    }
                }
            },
            'theme': {
                'version': '1.0.0',
                'name': 'dark_default',
                'colors': {'primary': '#1E1E1E', 'secondary': '#2D2D2D', 'accent': '#0078D4', 'text': '#FFFFFF'},
                'typography': {'fontFamily': 'Segoe UI', 'fontSize': {'default': 10, 'header': 14}},
                'layout': {'appCardLayout': 'grid', 'appCardColumns': 3}
            },
            'updates': {
                'version': '1.0.0',
                'enabled': False,
                'defaults': {
                    'timeoutSeconds': 30,
                    'maxPackageBytes': 2 * 1024 * 1024 * 1024
                },
                'apps': {}
            },
            'catalog': {
                'version': '1.0.0',
                'apps': []
            },
            'ai': {
                'version': '1.0.0',
                'enabled': False,
                'provider': 'ollama',
                'endpoint': 'http://127.0.0.1:11434',
                'model': 'qwen3.8:27b',
                'apiKeyName': 'ai-provider',
                'broker': {'host': '127.0.0.1', 'port': 43001},
                'performance': {
                    'profile': 'efficient',
                    'maxConcurrentRequests': 1,
                    'timeoutSeconds': 180,
                    'keepAlive': '0'
                },
                'tasks': {
                    'general': {
                        'model': 'qwen3.8:27b',
                        'allowedOperations': ['explain-error', 'suggest']
                    }
                }
            }
        }

        return defaults.get(config_name, {})

    @staticmethod
    def _get_schema_name(config_name: str) -> str:
        """Return the schema associated with a configuration name."""
        if config_name in ("hub", "theme", "updates", "catalog", "ai"):
            return config_name
        if config_name == "app" or config_name.startswith("app:"):
            return "app"
        raise ValueError(f"Unknown config type: {config_name}")

    def clear_cache(self, config_name: Optional[str] = None) -> None:
        """
        Clear configuration cache.
        
        Args:
            config_name: Specific config to clear, or None to clear all
        """
        if config_name:
            if config_name in self._config_cache:
                del self._config_cache[config_name]
                logger.debug(f"Cleared cache for {config_name}")
        else:
            self._config_cache.clear()
            logger.debug("Cleared all config cache")

    def get_all_paths(self) -> Dict[str, str]:
        """
        Get all configured paths from hub config.
        
        Returns:
            Dict[str, str]: Mapping of path names to values
        """
        hub_config = self.load_config('hub')
        return hub_config.get('paths', {})


# Global singleton
_config_manager = None


def get_config_manager() -> ConfigManager:
    """
    Get or create the global ConfigManager instance.
    
    Returns:
        ConfigManager: Singleton instance
    """
    global _config_manager
    if _config_manager is None:
        _config_manager = ConfigManager()
    return _config_manager
