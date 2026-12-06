"""One Snugger window per Windows session.

A second launch should not bring up a dialog that tells the person to hunt for
the tray. It should wake the window that is already there. A local socket does
that reliably, including when the window is hidden or minimised.
"""

from __future__ import annotations

import getpass
import hashlib
import os
import re
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from .logging_setup import get_logger

log = get_logger("snugger.single_instance")

MESSAGE = b"show\n"
ACK = b"ok\n"


def instance_key(profile: str, data_dir: Path | None = None) -> str:
    """A per-user, per-profile pipe name. Windows allows most printable names."""
    user = re.sub(r"[^A-Za-z0-9_.-]+", "-", getpass.getuser() or "user")
    scope = ""
    if data_dir is not None:
        location = os.path.normcase(str(data_dir.resolve()))
        scope = "-" + hashlib.sha256(location.encode("utf-8")).hexdigest()[:16]
    return f"snugger-{profile}-{user}{scope}"


class SingleInstance(QObject):
    show_requested = Signal()

    def __init__(self, key: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self._server: QLocalServer | None = None
        self._clients: list[QLocalSocket] = []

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
        if not socket.bytesAvailable():
            socket.waitForReadyRead(timeout_ms)
        response = bytes(socket.readAll())
        socket.disconnectFromServer()
        return response == ACK

    def close(self) -> None:
        for socket in list(self._clients):
            try:
                socket.abort()
            except Exception:
                pass
            socket.deleteLater()
        self._clients.clear()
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
            # The parent keeps the C++ socket alive even if Python's wrapper
            # is collected, and direct connections avoid lambdas that would
            # otherwise hold a stale wrapper after the test or window closes.
            socket.setParent(self)
            self._clients.append(socket)
            socket.readyRead.connect(self._read_ready)
            socket.disconnected.connect(self._drop_client)
            if socket.bytesAvailable():
                self._read_socket(socket)

    def _read_ready(self) -> None:
        socket = self.sender()
        if isinstance(socket, QLocalSocket):
            self._read_socket(socket)

    def _drop_client(self) -> None:
        socket = self.sender()
        if isinstance(socket, QLocalSocket):
            if socket in self._clients:
                self._clients.remove(socket)
            socket.deleteLater()

    def _read_socket(self, socket: QLocalSocket) -> None:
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
