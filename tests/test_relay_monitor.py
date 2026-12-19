"""Tests for the window. They use temporary folders only, never the real relay."""

import json
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relay_launch as rl  # noqa: E402
import relay_monitor as rm  # noqa: E402
from test_relay_launch import FakePopen  # noqa: E402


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


class StartButtonTests(unittest.TestCase):
    """The process start and the confirmation dialog are test doubles."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.session = self.tmp / "_relay" / "_s"
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.inbox = self.session / "to_builder" / "0001_architect_to_s.md"
        write(self.inbox, "status: new\n\nbody\n")
        self.set_state()
        write(self.tmp / "settings.json",
              json.dumps({"relay_dir": str(self.tmp / "_relay")}))

        self.root = tk.Tk()
        self.root.withdraw()
        self.popen = FakePopen()
        self.questions = []
        self.answer = True

        def ask(title, text, **kwargs):
            self.questions.append(text)
            return self.answer
        patcher = mock.patch.object(rm.messagebox, "askyesno", ask)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.root.destroy()
        self._tmp.cleanup()

    def set_state(self, name="p18"):
        write(self.session / "STATE.md",
              f"session_name: {name}\nwork_folder: {self.work}\n\n")

    def start(self):
        launcher = rl.Launcher(self.tmp / "launch_log.txt", popen=self.popen)
        return rm.RelayMonitor(self.root, settings_path=self.tmp / "settings.json",
                               launcher=launcher)

    def enabled(self, monitor):
        return not monitor._buttons[0].instate(["disabled"])

    def test_click_and_yes_starts_the_session(self):
        monitor = self.start()
        self.assertTrue(self.enabled(monitor))
        monitor._buttons[0].invoke()
        self.assertEqual(self.questions, [
            f"Start p18 in {self.work}? Make sure this session isn't open anywhere "
            "else (Antigravity or another terminal). Two windows on one session can "
            "lose messages."])
        [(args, kwargs)] = self.popen.calls
        self.assertEqual(args, ["cmd", "/k", "claude", "--resume", "p18",
                                "check your relay inbox"])
        self.assertEqual(kwargs["cwd"], str(self.work))

    def test_no_starts_nothing(self):
        self.answer = False
        monitor = self.start()
        monitor._buttons[0].invoke()
        self.assertEqual(len(self.questions), 1)
        self.assertEqual(self.popen.calls, [])
        self.assertFalse((self.tmp / "launch_log.txt").exists())

    def test_checks_never_start_anything(self):
        monitor = self.start()
        monitor.check()
        monitor.check_now()
        self.assertEqual((self.questions, self.popen.calls), ([], []))

    def test_disabled_until_the_terminal_is_closed(self):
        monitor = self.start()
        monitor._buttons[0].invoke()
        self.assertFalse(self.enabled(monitor))
        monitor._buttons[0].invoke()
        monitor.check()
        self.assertFalse(self.enabled(monitor))
        self.assertEqual(len(self.popen.calls), 1)
        self.popen.processes[0].close()
        monitor.check()
        self.assertTrue(self.enabled(monitor))

    def test_message_read_since_the_last_check_is_not_started(self):
        monitor = self.start()
        write(self.inbox, "status: read\n\nbody\n")
        monitor._buttons[0].invoke()  # still enabled from the last check
        self.assertEqual((self.questions, self.popen.calls), ([], []))
        self.assertFalse(self.enabled(monitor))

    def test_disabled_button_has_a_tooltip_saying_why(self):
        (self.session / "STATE.md").unlink()
        monitor = self.start()
        self.assertFalse(self.enabled(monitor))
        button = monitor._buttons[0]
        button.event_generate("<Enter>")
        [tip] = [w for w in button.winfo_children() if isinstance(w, tk.Toplevel)]
        self.assertIn("STATE.md", tip.winfo_children()[0].cget("text"))
        button.event_generate("<Leave>")
        self.assertEqual(button.winfo_children(), [])

    def test_failed_start_is_shown(self):
        self.popen.error = OSError("no console")
        monitor = self.start()
        monitor._buttons[0].invoke()
        self.assertIn("no console", monitor.message.cget("text"))

    def test_the_relay_is_not_changed(self):
        def snapshot():
            return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in (self.tmp / "_relay").rglob("*")}
        before = snapshot()
        self.start()._buttons[0].invoke()
        self.assertEqual(len(self.popen.calls), 1)
        self.assertEqual(snapshot(), before)


if __name__ == "__main__":
    unittest.main()
