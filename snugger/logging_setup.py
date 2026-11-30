"""One log file, rotated, with a console mirror while developing."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from .paths import LOG_FILE, ensure_dirs

_CONFIGURED = False


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    global _CONFIGURED
    logger = logging.getLogger("snugger")
    if _CONFIGURED:
        return logger

    ensure_dirs()
    logger.setLevel(level)
    logger.propagate = False
    fmt = logging.Formatter(
        "%(asctime)s  %(levelname)-7s  %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )

    try:
        file_handler = RotatingFileHandler(
            LOG_FILE, maxBytes=1_500_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)
        logger.addHandler(file_handler)
    except OSError:
        pass

    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(fmt)
    logger.addHandler(stream)
    _CONFIGURED = True
    return logger


def get_logger(name: str = "snugger") -> logging.Logger:
    setup_logging()
    return logging.getLogger(name)
