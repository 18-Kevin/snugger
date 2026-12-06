from __future__ import annotations

import os
import threading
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

        second = SingleInstance(key)
        result: list[bool] = []

        # Named pipes are occasionally slow on a loaded Windows runner. A
        # second launch should be idempotent, so retry the notification a few
        # times rather than making the suite depend on one scheduling race.
        for _attempt in range(3):
            worker = threading.Thread(
                target=lambda: result.append(second.notify_existing(1_000)),
                daemon=True,
            )
            worker.start()
            deadline = time.monotonic() + 2
            while not seen and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            worker.join(2)
            if seen:
                break

        self.assertTrue(seen)
        self.assertTrue(result and any(result))
        second.close()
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
