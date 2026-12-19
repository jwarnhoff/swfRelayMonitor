"""Tests for the window. They use temporary folders only, never the real relay."""

import json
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
        settings = Path(self._tmp.name) / "settings.json"
        write(settings, json.dumps({"relay_dir": str(self.relay)}))
        return rm.RelayMonitor(self.root, settings_path=settings)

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


class RelayDirSettingTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.settings = self.tmp / "settings.json"
        self.root = tk.Tk()
        self.root.withdraw()

    def tearDown(self):
        self.root.destroy()
        self._tmp.cleanup()

    def start(self):
        return rm.RelayMonitor(self.root, settings_path=self.settings)

    def set_relay_dir(self, relay_dir):
        write(self.settings, json.dumps({"relay_dir": str(relay_dir)}))

    def test_missing_setting_shows_how_to_set_it(self):
        text = self.start().message.cget("text")
        self.assertIn("relay_dir", text)
        self.assertIn(str(self.settings), text)

    def test_folder_that_does_not_exist_is_named(self):
        self.set_relay_dir(self.tmp / "nowhere")
        text = self.start().message.cget("text")
        self.assertIn(str(self.tmp / "nowhere"), text)
        self.assertIn(str(self.settings), text)

    def test_relay_dir_set_while_running_is_picked_up(self):
        monitor = self.start()
        write(self.tmp / "_relay" / "_s" / "to_architect" / "0001_s_to_architect.md",
              stop_report())
        self.set_relay_dir(self.tmp / "_relay")
        monitor.check()
        self.assertEqual(monitor.message.cget("text"), "")
        self.assertEqual(monitor._rows[0][0].cget("text"), "_s")


if __name__ == "__main__":
    unittest.main()
