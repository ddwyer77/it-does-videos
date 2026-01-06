"""Logging utilities that write to both file and UI."""

import logging
from pathlib import Path
from datetime import datetime
from typing import Optional, Callable


class DualLogger:
    """Logger that writes to both file and UI callback."""
    
    def __init__(self, log_file: Path, ui_callback: Optional[Callable[[str], None]] = None):
        """
        Initialize logger.
        
        Args:
            log_file: Path to log file
            ui_callback: Optional callback function that receives log messages for UI display
        """
        self.log_file = log_file
        self.ui_callback = ui_callback
        
        # Ensure log directory exists
        log_file.parent.mkdir(parents=True, exist_ok=True)
        
        # Create file logger
        self.logger = logging.getLogger(f"BatchVideoBuilder_{id(self)}")
        self.logger.setLevel(logging.DEBUG)
        self.logger.handlers.clear()  # Clear any existing handlers
        
        # File handler
        file_handler = logging.FileHandler(log_file)
        file_handler.setLevel(logging.DEBUG)
        formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
        file_handler.setFormatter(formatter)
        self.logger.addHandler(file_handler)
        
        self.info(f"Log initialized: {log_file}")
    
    def _log_and_callback(self, level: int, message: str):
        """Log to file and call UI callback if set."""
        self.logger.log(level, message)
        
        if self.ui_callback:
            timestamp = datetime.now().strftime("%H:%M:%S")
            level_name = logging.getLevelName(level)
            formatted = f"[{timestamp}] {level_name}: {message}"
            self.ui_callback(formatted)
    
    def debug(self, message: str):
        """Log debug message."""
        self._log_and_callback(logging.DEBUG, message)
    
    def info(self, message: str):
        """Log info message."""
        self._log_and_callback(logging.INFO, message)
    
    def warning(self, message: str):
        """Log warning message."""
        self._log_and_callback(logging.WARNING, message)
    
    def error(self, message: str):
        """Log error message."""
        self._log_and_callback(logging.ERROR, message)
    
    def critical(self, message: str):
        """Log critical message."""
        self._log_and_callback(logging.CRITICAL, message)

