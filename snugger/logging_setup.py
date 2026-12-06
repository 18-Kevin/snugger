"""One log file, rotated, with a console mirror while developing.

A second file receives the low-level traceback written by ``faulthandler`` if
the process hits a native crash, where the normal Python log cannot run. The
Settings page can bundle both files (redacted) for support.
"""

from __future__ import annotations

import faulthandler
import logging
import sys
from logging.handlers import RotatingFileHandler

from .paths import CRASH_FILE, IS_FROZEN, LOG_FILE, PROFILE, ensure_dirs

_CONFIGURED = False
_CRASH_HANDLE = None
_ORIGINAL_EXCEPTHOOK = sys.excepthook


def _enable_crash_log() -> None:
    """Keep a native-crash traceback on disk for the next diagnostics bundle."""
    global _CRASH_HANDLE
    if _CRASH_HANDLE is not None:
        return
    try:
        _CRASH_HANDLE = CRASH_FILE.open("a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=_CRASH_HANDLE, all_threads=True)
    except (OSError, ValueError):
        _CRASH_HANDLE = None


def _log_uncaught(exc_type, exc, traceback) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        _ORIGINAL_EXCEPTHOOK(exc_type, exc, traceback)
        return
    logging.getLogger("snugger").critical(
        "Unhandled exception", exc_info=(exc_type, exc, traceback)
    )
    _ORIGINAL_EXCEPTHOOK(exc_type, exc, traceback)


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

    # A windowed installed build has no console. Keep the stream handler for
    # source runs, but do not let a missing stdout turn logging into an error.
    if sys.stdout is not None:
        stream = logging.StreamHandler(sys.stdout)
        stream.setFormatter(fmt)
        logger.addHandler(stream)
    _enable_crash_log()
    sys.excepthook = _log_uncaught
    _CONFIGURED = True

    from . import __version__

    logger.info(
        "Snugger %s starting (%s build, profile %s)",
        __version__,
        "installed" if IS_FROZEN else "source",
        PROFILE,
    )
    return logger


def get_logger(name: str = "snugger") -> logging.Logger:
    setup_logging()
    return logging.getLogger(name)
