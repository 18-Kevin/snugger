"""One Snugger window per Windows session.

A second launch should not bring up a dialog that tells the person to hunt for
the tray. It should wake the window that is already there. A local socket does
that reliably, including when the window is hidden or minimised.
"""

from __future__ import annotations

import getpass
import re

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from .logging_setup import get_logger

log = get_logger("snugger.single_instance")

MESSAGE = b"show\n"
ACK = b"ok\n"


def instance_key(profile: str) -> str:
    """A per-user, per-profile pipe name. Windows allows most printable names."""
    user = re.sub(r"[^A-Za-z0-9_.-]+", "-", getpass.getuser() or "user")
    return f"snugger-{profile}-{user}"


class SingleInstance(QObject):
    show_requested = pyqtSignal()

    def __init__(self, key: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self._server: QLocalServer | None = None

    def listen(self) -> bool:
        """Become the instance that answers later launches."""
        if self._server is not None:
            return True
        # A crashed process can leave a dead pipe behind. Windows will not let
        # us bind it until the old name is removed.
        QLocalServer.removeServer(self.key)
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not server.listen(self.key):
            log.warning("Could not listen on %s: %s", self.key, server.errorString())
            server.deleteLater()
            return False
        server.newConnection.connect(self._accept)
        self._server = server
        return True

    def notify_existing(self, timeout_ms: int = 500) -> bool:
        """Ask the running instance to show itself. False means nobody answered."""
        socket = QLocalSocket()
        socket.connectToServer(self.key)
        if not socket.waitForConnected(timeout_ms):
            socket.abort()
            return False
        socket.write(MESSAGE)
        socket.flush()
        socket.waitForBytesWritten(timeout_ms)
        # Wait for the running copy to confirm it read the request. Without
        # this, a fast process exit can close the pipe before the message lands.
        socket.waitForReadyRead(timeout_ms)
        socket.readAll()
        socket.disconnectFromServer()
        return True

    def close(self) -> None:
        if self._server is None:
            return
        self._server.close()
        QLocalServer.removeServer(self.key)
        self._server.deleteLater()
        self._server = None

    def _accept(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            if socket is None:
                continue
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(socket.deleteLater)
            if socket.bytesAvailable():
                self._read(socket)

    def _read(self, socket: QLocalSocket) -> None:
        message = bytes(socket.readAll()).strip()
        if message == b"show":
            self.show_requested.emit()
        try:
            socket.write(ACK)
            socket.flush()
            socket.waitForBytesWritten(200)
        except Exception:
            pass
        socket.disconnectFromServer()
