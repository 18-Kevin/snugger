"""A real global hotkey on Windows, with a graceful fallback.

Ctrl+Space is registered with the OS so it works while another app has focus.
If Windows refuses (another program owns the combination), the caller can fall
back to a normal application shortcut.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer
from PySide6.QtWidgets import QApplication

from .logging_setup import get_logger

log = get_logger("snugger.hotkey")

WM_HOTKEY = 0x0312
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
HOTKEY_ID = 0xB001


class GlobalHotkey(QAbstractNativeEventFilter):
    def __init__(self, callback: Callable[[], None]) -> None:
        super().__init__()
        self.callback = callback
        self.registered = False
        self._installed = False

    def register(self) -> bool:
        if sys.platform != "win32":
            return False
        try:
            user32 = ctypes.windll.user32
            self.registered = bool(
                user32.RegisterHotKey(
                    None, HOTKEY_ID, MOD_CONTROL | MOD_NOREPEAT, VK_SPACE
                )
            )
        except Exception:
            log.exception("Could not register the global hotkey")
            self.registered = False
        if self.registered:
            app = QApplication.instance()
            if app is not None:
                app.installNativeEventFilter(self)
                self._installed = True
        else:
            log.info("Ctrl+Space is owned by another program; using a local shortcut.")
        return self.registered

    def unregister(self) -> None:
        if not self.registered:
            return
        try:
            ctypes.windll.user32.UnregisterHotKey(None, HOTKEY_ID)
        except Exception:
            pass
        self.registered = False
        if self._installed:
            app = QApplication.instance()
            if app is not None:
                app.removeNativeEventFilter(self)
            self._installed = False

    def nativeEventFilter(self, event_type, message):
        if not self.registered:
            return False, 0
        try:
            if bytes(event_type) != b"windows_generic_MSG":
                return False, 0
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and int(msg.wParam) == HOTKEY_ID:
                QTimer.singleShot(0, self.callback)
                return True, 0
        except Exception:
            log.debug("Hotkey filter ignored a message", exc_info=True)
        return False, 0
