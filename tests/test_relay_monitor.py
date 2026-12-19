"""Tests for the window. They use temporary folders only, never the real relay."""

import json
import os
import sys
import tempfile
import time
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


class WindowTest(unittest.TestCase):
    """A hidden window whose .env and settings.json are in a temporary folder."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name).resolve()
        self.root = tk.Tk()
        self.root.withdraw()
        # Settings in this machine's environment would win over the test's .env.
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("RELAY_DIR", None)
        os.environ.pop("CLAUDE_PERMISSION_MODE", None)

    def tearDown(self):
        for timer in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(timer)
        self.root.destroy()
        self._tmp.cleanup()

    def set_relay_dir(self, relay_dir):
        write(self.tmp / ".env", f"RELAY_DIR={relay_dir}\n")

    def open_window(self, **kwargs):
        return rm.RelayMonitor(self.root, settings_path=self.tmp / "settings.json",
                               env_path=self.tmp / ".env", **kwargs)


class BellTests(WindowTest):
    def setUp(self):
        super().setUp()
        self.relay = self.tmp / "_relay"
        self.arch = self.relay / "_s" / "to_architect"
        self.rings = 0

        def bell(*args, **kwargs):
            self.rings += 1
        self.root.bell = bell

    def start(self):
        self.relay.mkdir(exist_ok=True)
        self.set_relay_dir(self.relay)
        return self.open_window()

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


class RelayDirSettingTests(WindowTest):
    def test_missing_env_file_shows_how_to_set_it(self):
        text = self.open_window().message.cget("text")
        for part in (".env.example", "RELAY_DIR", str(self.tmp)):
            self.assertIn(part, text)

    def test_env_file_without_relay_dir_shows_how_to_set_it(self):
        write(self.tmp / ".env", "# nothing set\n")
        self.assertIn("RELAY_DIR", self.open_window().message.cget("text"))

    def test_folder_that_does_not_exist_is_named(self):
        self.set_relay_dir("nowhere")
        text = self.open_window().message.cget("text")
        for part in (str(self.tmp / "nowhere"), ".env.example", "RELAY_DIR"):
            self.assertIn(part, text)

    def test_relay_dir_set_while_running_is_picked_up(self):
        monitor = self.open_window()
        write(self.tmp / "_relay" / "_s" / "to_architect" / "0001_s_to_architect.md",
              stop_report())
        self.set_relay_dir("_relay")
        monitor.check()
        self.assertEqual(monitor.message.cget("text"), "")
        self.assertEqual(monitor._rows[0][0].cget("text"), "_s")

    def test_relay_dir_in_an_old_settings_file_is_ignored(self):
        relay = self.tmp / "_relay"
        relay.mkdir()
        write(self.tmp / "settings.json", json.dumps({"relay_dir": str(relay)}))
        self.assertIn("isn't set", self.open_window().message.cget("text"))


class OwnFilesTests(unittest.TestCase):
    def test_the_tools_files_are_next_to_the_script(self):
        folder = Path(rm.__file__).resolve().parent
        self.assertEqual([rm.ENV_PATH, rm.SETTINGS_PATH, rm.LAUNCH_LOG_PATH, rm.LOGS_DIR],
                         [folder / ".env", folder / "settings.json",
                          folder / "launch_log.txt", folder / "logs"])


class StartButtonTests(WindowTest):
    """The process start and the confirmation dialog are test doubles."""

    def setUp(self):
        super().setUp()
        self.session = self.tmp / "_relay" / "_s"
        self.work = self.tmp / "work"
        self.work.mkdir()
        self.inbox = self.session / "to_builder" / "0001_architect_to_s.md"
        write(self.inbox, "status: new\n\nbody\n")
        self.set_state()
        self.set_relay_dir(self.tmp / "_relay")
        self.popen = FakePopen()
        self.questions = []
        self.answer = True

        def ask(title, text, **kwargs):
            self.questions.append(text)
            return self.answer
        patcher = mock.patch.object(rm.messagebox, "askyesno", ask)
        patcher.start()
        self.addCleanup(patcher.stop)

    def set_state(self, name="p18"):
        write(self.session / "STATE.md",
              f"session_name: {name}\nwork_folder: {self.work}\n\n")

    def start(self):
        launcher = rl.Launcher(self.tmp / "launch_log.txt", self.tmp / "logs",
                               popen=self.popen)
        return self.open_window(launcher=launcher)

    def enabled(self, monitor, buttons="_buttons"):
        return not getattr(monitor, buttons)[0].instate(["disabled"])

    def run_cell(self, monitor):
        return monitor._rows[0][rm.RUN_COL]

    def test_click_and_yes_starts_the_session(self):
        monitor = self.start()
        self.assertTrue(self.enabled(monitor))
        monitor._buttons[0].invoke()
        self.assertEqual(self.questions, [
            f"Run _s in {self.work}? It opens in its own window, where you can watch "
            "and answer its questions, and closes when the work is finished (mode: "
            "acceptEdits). Make sure this session isn't open anywhere else "
            "(Antigravity or a terminal)."])
        [(args, kwargs)] = self.popen.calls
        self.assertEqual(args[args.index("-Session") + 1], "p18")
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

    def test_disabled_until_the_run_ends(self):
        monitor = self.start()
        monitor._buttons[0].invoke()
        self.assertFalse(self.enabled(monitor))
        monitor._buttons[0].invoke()
        monitor.check()
        self.assertFalse(self.enabled(monitor))
        self.assertEqual(len(self.popen.calls), 1)
        self.popen.processes[0].exit()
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

    def test_missing_powershell_is_explained(self):
        self.popen.error = FileNotFoundError("no file")
        monitor = self.start()
        monitor._buttons[0].invoke()
        self.assertIn("PATH", monitor.message.cget("text"))

    def test_mode_from_env_file_is_used(self):
        write(self.tmp / ".env", "RELAY_DIR=_relay\nCLAUDE_PERMISSION_MODE=plan\n")
        self.start()._buttons[0].invoke()
        self.assertIn("(mode: plan)", self.questions[0])
        self.assertIn("plan", self.popen.calls[0][0])

    def test_auto_mode_can_be_started(self):
        write(self.tmp / ".env", "RELAY_DIR=_relay\nCLAUDE_PERMISSION_MODE=auto\n")
        self.start()._buttons[0].invoke()
        args = self.popen.calls[0][0]
        self.assertEqual(args[args.index("-Mode") + 1], "auto")

    def test_disallowed_mode_disables_start_and_says_why(self):
        write(self.tmp / ".env",
              "RELAY_DIR=_relay\nCLAUDE_PERMISSION_MODE=bypassPermissions\n")
        monitor = self.start()
        self.assertFalse(self.enabled(monitor))
        self.assertIn("bypassPermissions", monitor._tooltips[0].text)

    def test_mode_changed_since_the_last_check_is_not_started(self):
        monitor = self.start()
        write(self.tmp / ".env",
              "RELAY_DIR=_relay\nCLAUDE_PERMISSION_MODE=bypassPermissions\n")
        monitor._buttons[0].invoke()
        self.assertEqual((self.questions, self.popen.calls), ([], []))

    def test_run_column(self):
        monitor = self.start()
        self.assertEqual(self.run_cell(monitor).cget("text"), "")
        monitor._buttons[0].invoke()
        self.assertEqual(self.run_cell(monitor).cget("text"), "running 0m")
        normal = self.run_cell(monitor).cget("fg")
        self.popen.processes[0].exit(2)
        monitor.check()
        self.assertRegex(self.run_cell(monitor).cget("text"),
                         r"^failed \d\d:\d\d \(exit 2\)$")
        self.assertNotEqual(self.run_cell(monitor).cget("fg"), normal)
        monitor._buttons[0].invoke()
        self.popen.processes[1].exit(0)
        monitor.check()
        self.assertRegex(self.run_cell(monitor).cget("text"), r"^done \d\d:\d\d$")
        self.assertEqual(self.run_cell(monitor).cget("fg"), normal)

    def test_the_end_of_a_run_shows_without_waiting_for_a_check(self):
        monitor = self.start()
        monitor._buttons[0].invoke()
        self.popen.processes[0].exit(0)
        deadline = time.monotonic() + 5
        while "done" not in self.run_cell(monitor).cget("text"):
            self.assertLess(time.monotonic(), deadline, "still shown as running")
            self.root.update()
            time.sleep(0.02)

    def test_stop_asks_then_ends_the_run(self):
        monitor = self.start()
        self.assertFalse(self.enabled(monitor, "_stop_buttons"))
        monitor._buttons[0].invoke()
        self.assertTrue(self.enabled(monitor, "_stop_buttons"))

        self.answer = False
        monitor._stop_buttons[0].invoke()
        self.assertEqual(self.questions[-1],
                         "Stop _s? It may be in the middle of a change. Its work so far "
                         "is saved in the session, but an unfinished edit may be left "
                         "half-done.")
        self.assertEqual(list((self.tmp / "logs").glob("*.close")), [])

        self.answer = True
        monitor._stop_buttons[0].invoke()
        self.assertEqual(len(list((self.tmp / "logs").glob("*.close"))), 1)
        self.popen.processes[0].exit(0)
        monitor.check()
        self.assertRegex(self.run_cell(monitor).cget("text"), r"^stopped \d\d:\d\d$")
        self.assertFalse(self.enabled(monitor, "_stop_buttons"))

    def test_log_opens_the_newest_log(self):
        monitor = self.start()
        self.assertFalse(self.enabled(monitor, "_log_buttons"))
        write(self.tmp / "logs" / "p18_2026-01-31_090000.txt", "old")
        newest = self.tmp / "logs" / "p18_2026-02-01_090000.txt"
        write(newest, "new")
        monitor.check()
        self.assertTrue(self.enabled(monitor, "_log_buttons"))
        with mock.patch.object(rm.os, "startfile") as startfile:
            monitor._log_buttons[0].invoke()
        startfile.assert_called_once_with(newest)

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
