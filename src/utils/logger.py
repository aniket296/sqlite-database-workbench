"""Rotating file logger and thread-safe GUI status queue handler."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import queue
from typing import Optional

from src.utils.config import get_app_log_level, get_log_path


class QueueLogHandler(logging.Handler):
    """Thread-safe logging handler that pushes formatted records to a queue for GUI status bars."""

    def __init__(self, log_queue: queue.Queue[str], max_queue_size: int = 500) -> None:
        super().__init__()
        self.log_queue = log_queue
        self._max_queue_size = max_queue_size

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            if self.log_queue.qsize() >= self._max_queue_size:
                try:
                    self.log_queue.get_nowait()
                except queue.Empty:
                    pass
            self.log_queue.put_nowait(msg)
        except Exception:
            self.handleError(record)


_STATUS_QUEUE: queue.Queue[str] = queue.Queue()
_CONFIGURED = False


def get_status_queue() -> queue.Queue[str]:
    """Return the shared thread-safe queue receiving status log messages."""
    return _STATUS_QUEUE


def setup_logging(level: Optional[str] = None) -> logging.Logger:
    """Configure root workbench logger with rotating file handler and GUI queue handler."""
    global _CONFIGURED
    logger = logging.getLogger("sqlite_workbench")
    log_level_name = (level or get_app_log_level()).upper()
    log_level = getattr(logging, log_level_name, logging.INFO)
    logger.setLevel(log_level)

    if not _CONFIGURED:
        file_formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        ui_formatter = logging.Formatter("%(levelname)s: %(message)s")

        try:
            log_path = get_log_path()
            file_handler = RotatingFileHandler(
                filename=str(log_path),
                maxBytes=2 * 1024 * 1024,
                backupCount=3,
                encoding="utf-8",
            )
            file_handler.setFormatter(file_formatter)
            logger.addHandler(file_handler)
        except OSError:
            stream_handler = logging.StreamHandler()
            stream_handler.setFormatter(file_formatter)
            logger.addHandler(stream_handler)

        queue_handler = QueueLogHandler(_STATUS_QUEUE)
        queue_handler.setFormatter(ui_formatter)
        logger.addHandler(queue_handler)
        logger.propagate = False
        _CONFIGURED = True

    return logger


def get_logger(name: str = "sqlite_workbench") -> logging.Logger:
    """Return a child logger under the configured sqlite_workbench namespace."""
    setup_logging()
    if name == "sqlite_workbench" or name.startswith("sqlite_workbench."):
        return logging.getLogger(name)
    return logging.getLogger(f"sqlite_workbench.{name}")
