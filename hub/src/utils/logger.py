"""
Logger Module

Provides centralized logging for AVDeck Hub.
Logs to both console and rotating file in shared/data/logs/
All paths are relative (portable).
"""

import logging
import logging.handlers
from pathlib import Path
from typing import Optional

if __package__:
    from .path_resolver import get_resolver
else:
    from path_resolver import get_resolver


# Logger configuration
LOG_FORMAT = '[%(asctime)s] [%(levelname)-8s] [%(name)s] %(message)s'
LOG_DATE_FORMAT = '%Y-%m-%d %H:%M:%S'
LOG_FILENAME = 'avdeck.log'
MAX_LOG_SIZE = 5 * 1024 * 1024  # 5 MB
BACKUP_COUNT = 5  # Keep 5 backup log files
CONSOLE_LEVEL = logging.INFO
FILE_LEVEL = logging.DEBUG


class LoggerManager:
    """
    Centralized logger management for AVDeck Hub.
    Ensures all modules use consistent logging configuration.
    """

    _initialized = False
    _root_logger: Optional[logging.Logger] = None

    @classmethod
    def initialize(cls) -> logging.Logger:
        """
        Initialize the logging system.
        
        Returns:
            logging.Logger: Configured root logger
            
        Raises:
            OSError: If log directory cannot be created
        """
        if cls._initialized:
            return cls._root_logger

        # Get log directory from path resolver
        resolver = get_resolver()
        try:
            log_dir = resolver.ensure_path_exists('logs')
        except OSError as e:
            raise OSError(f"Failed to initialize logging: {e}")

        # Get or create root logger
        cls._root_logger = logging.getLogger('AVDeck')
        cls._root_logger.setLevel(FILE_LEVEL)

        # Remove existing handlers to avoid duplicates
        cls._root_logger.handlers.clear()

        # Create formatter
        formatter = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)

        # Console Handler (INFO and above)
        console_handler = logging.StreamHandler()
        console_handler.setLevel(CONSOLE_LEVEL)
        console_handler.setFormatter(formatter)
        cls._root_logger.addHandler(console_handler)

        # File Handler (DEBUG and above, with rotation)
        log_file = Path(log_dir) / LOG_FILENAME
        try:
            file_handler = logging.handlers.RotatingFileHandler(
                str(log_file),
                maxBytes=MAX_LOG_SIZE,
                backupCount=BACKUP_COUNT,
                encoding='utf-8'
            )
            file_handler.setLevel(FILE_LEVEL)
            file_handler.setFormatter(formatter)
            cls._root_logger.addHandler(file_handler)
        except OSError as e:
            # Log to console if file handler fails
            console_handler.emit(
                logging.LogRecord(
                    name='AVDeck.Logger',
                    level=logging.WARNING,
                    pathname='',
                    lineno=0,
                    msg=f"Failed to create file handler: {e}",
                    args=(),
                    exc_info=None
                )
            )

        cls._initialized = True
        
        # Log successful initialization
        cls._root_logger.debug(f"Logging initialized. Log file: {log_file}")

        return cls._root_logger

    @classmethod
    def get_logger(cls, name: str) -> logging.Logger:
        """
        Get a logger for a specific module.
        
        Args:
            name: Module name (typically __name__)
            
        Returns:
            logging.Logger: Configured logger for the module
        """
        if not cls._initialized:
            cls.initialize()
        return logging.getLogger(f'AVDeck.{name}')

    @classmethod
    def set_console_level(cls, level: int) -> None:
        """
        Change console logging level at runtime.
        
        Args:
            level: Logging level (logging.DEBUG, INFO, WARNING, ERROR, CRITICAL)
        """
        if cls._root_logger:
            for handler in cls._root_logger.handlers:
                if isinstance(handler, logging.StreamHandler):
                    handler.setLevel(level)

    @classmethod
    def set_file_level(cls, level: int) -> None:
        """
        Change file logging level at runtime.
        
        Args:
            level: Logging level (logging.DEBUG, INFO, WARNING, ERROR, CRITICAL)
        """
        if cls._root_logger:
            for handler in cls._root_logger.handlers:
                if isinstance(handler, logging.handlers.RotatingFileHandler):
                    handler.setLevel(level)


def initialize_logging() -> logging.Logger:
    """
    Initialize logging and return root logger.
    
    Returns:
        logging.Logger: Root logger for AVDeck
    """
    return LoggerManager.initialize()


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger for a specific module.
    
    Args:
        name: Module name (typically __name__)
        
    Returns:
        logging.Logger: Configured logger for the module
        
    Example:
        from logger import get_logger
        logger = get_logger(__name__)
        logger.info("Module started")
    """
    return LoggerManager.get_logger(name)
