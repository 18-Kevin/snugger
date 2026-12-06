from __future__ import annotations

import os
import subprocess
import sys
import time
import unittest
import uuid

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from snugger.single_instance import SingleInstance, instance_key  # noqa: E402
from tests.qtapp import APP  # noqa: E402


class SingleInstanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = APP

    def test_second_launch_asks_the_first_to_show(self) -> None:
        key = f"snugger-test-{uuid.uuid4().hex}"
        first = SingleInstance(key)
        self.assertTrue(first.listen())
        seen: list[bool] = []
        first.show_requested.connect(lambda: seen.append(True))

        client = (
            "import sys; from PySide6.QtCore import QCoreApplication; "
            "from snugger.single_instance import SingleInstance; "
            "app = QCoreApplication([]); "
            "raise SystemExit(0 if SingleInstance(sys.argv[1]).notify_existing(3000) else 1)"
        )
        worker = subprocess.Popen([sys.executable, "-c", client, key])
        try:
            deadline = time.monotonic() + 8
            while worker.poll() is None and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            self.assertEqual(worker.poll(), 0)
            self.assertTrue(seen)
        finally:
            if worker.poll() is None:
                worker.kill()
            worker.wait()
            first.close()

    def test_nobody_listening_is_reported(self) -> None:
        instance = SingleInstance(f"snugger-test-{uuid.uuid4().hex}")
        self.assertFalse(instance.notify_existing(120))
        instance.close()

    def test_key_is_profile_and_user_specific(self) -> None:
        self.assertIn("second", instance_key("second"))
        self.assertNotEqual(instance_key("second"), instance_key("main"))


if __name__ == "__main__":
    unittest.main()
