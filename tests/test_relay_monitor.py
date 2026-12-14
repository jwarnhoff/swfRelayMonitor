"""Tests for the window's bell. They use temporary folders only, never the real relay."""

import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relay_monitor as rm  # noqa: E402


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def stop_report(status="new"):
    return f"from: _s\nto: architect\nstatus: {status}\n\nbody\n"


class BellTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.relay = Path(self._tmp.name) / "_relay"
        self.arch = self.relay / "_s" / "to_architect"
        self.root = tk.Tk()
        self.root.withdraw()
        self.rings = 0

        def bell(*args, **kwargs):
            self.rings += 1
        self.root.bell = bell

    def tearDown(self):
        self.root.destroy()
        self._tmp.cleanup()

    def start(self):
        self.relay.mkdir(exist_ok=True)
        return rm.RelayMonitor(self.root, relay_dir=self.relay,
                               settings_path=Path(self._tmp.name) / "settings.json")

    def test_each_new_message_rings_the_bell_exactly_once(self):
        write(self.arch / "0001_s_to_architect.md", stop_report())
        monitor = self.start()
        self.assertEqual(self.rings, 0)  # already there at start-up: no bell

        write(self.arch / "0002_s_to_architect.md", stop_report())
        monitor.check()
        self.assertEqual(self.rings, 1)
        monitor.check()  # still 'new': no second ring
        monitor.check_now()
        self.assertEqual(self.rings, 1)

        write(self.arch / "0003_s_to_architect.md", stop_report())
        monitor.check()
        self.assertEqual(self.rings, 2)
        monitor.check()
        self.assertEqual(self.rings, 2)

    def test_builder_and_read_messages_do_not_ring(self):
        monitor = self.start()
        write(self.relay / "_s" / "to_builder" / "0001_architect_to_s.md", stop_report())
        write(self.arch / "0001_s_to_architect.md", stop_report("read"))
        monitor.check()
        self.assertEqual(self.rings, 0)

    def test_new_message_opens_no_window(self):
        monitor = self.start()
        write(self.arch / "0001_s_to_architect.md", stop_report())
        monitor.check()
        self.assertEqual(self.rings, 1)
        windows = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)]
        self.assertEqual(windows, [])


if __name__ == "__main__":
    unittest.main()
