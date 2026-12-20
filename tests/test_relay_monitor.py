"""Tests for the window. They use temporary folders only, never the real relay."""

import json
import os
import sys
import tempfile
import time
import tkinter as tk
import unittest
import uuid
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
        os.environ.pop("AUTO_ANSWER", None)

    def tearDown(self):
        for timer in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(timer)
        self.root.destroy()
        self._tmp.cleanup()

    def set_relay_dir(self, relay_dir):
        write(self.tmp / ".env", f"RELAY_DIR={relay_dir}\n")

    def open_window(self, **kwargs):
        return rm.RelayMonitor(self.root, settings_path=self.tmp / "settings.json",
                               env_path=self.tmp / ".env",
                               projects_path=self.tmp / "projects.json",
                               sessions_path=self.tmp / "sessions_started.json", **kwargs)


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
        self.assertEqual([rm.ENV_PATH, rm.SETTINGS_PATH, rm.LAUNCH_LOG_PATH, rm.LOGS_DIR,
                          rm.PROJECTS_PATH, rm.SESSIONS_PATH],
                         [folder / ".env", folder / "settings.json",
                          folder / "launch_log.txt", folder / "logs",
                          folder / "projects.json", folder / "sessions_started.json"])


class StartButtonTests(WindowTest):
    """The process start and the confirmation dialog are test doubles."""

    ID = "6f1c2d3e-4a5b-4c6d-8e7f-0123456789ab"

    def setUp(self):
        super().setUp()
        self.session = self.tmp / "_relay" / "_s"
        self.work = self.tmp / "work"
        write(self.work / ".git" / "HEAD", "ref: refs/heads/main\n")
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

    def test_click_starts_the_session_without_a_dialog(self):
        monitor = self.start()
        self.assertTrue(self.enabled(monitor))
        monitor._buttons[0].invoke()
        self.assertEqual(self.questions, [])  # no dialog
        [(args, kwargs)] = self.popen.calls
        self.assertEqual(args[args.index("--resume") + 1], "p18")
        self.assertEqual(kwargs["cwd"], str(self.work))

    def test_first_start_creates_the_session_and_the_next_resumes_it(self):
        self.set_state(self.ID)
        sessions = rl.StartedSessions(self.tmp / "sessions_started.json")
        sessions.add(self.ID)
        monitor = self.start()
        monitor._buttons[0].invoke()
        args = self.popen.calls[0][0]
        at = args.index("--session-id")
        self.assertEqual(args[at:at + 4], ["--session-id", self.ID, "-n", "_s"])
        self.assertNotIn("--resume", args)
        self.assertTrue(sessions.is_started(self.ID))
        self.assertTrue(args[-1].startswith(
            f"First read {self.tmp / '_relay' / 'ROUTING.md'} and your "
            f"{self.session / 'STATE.md'}. "))

        self.popen.processes[0].exit(0)
        monitor.check()
        monitor._buttons[0].invoke()
        args = self.popen.calls[1][0]
        self.assertEqual(args[args.index("--resume") + 1], self.ID)
        self.assertNotIn("--session-id", args)

    def test_failed_first_start_leaves_the_session_not_started(self):
        self.set_state(self.ID)
        sessions = rl.StartedSessions(self.tmp / "sessions_started.json")
        sessions.add(self.ID)
        self.popen.error = OSError("no console")
        self.start()._buttons[0].invoke()
        self.assertFalse(sessions.is_started(self.ID))

    def test_session_that_cannot_be_marked_started_is_reported(self):
        self.set_state(self.ID)
        rl.StartedSessions(self.tmp / "sessions_started.json").add(self.ID)
        monitor = self.start()
        with mock.patch.object(rl.os, "replace", side_effect=OSError("disk full")):
            monitor._buttons[0].invoke()
        self.assertEqual(len(self.popen.calls), 1)
        self.assertIn("sessions_started.json", monitor.message.cget("text"))
        self.assertEqual(self.run_cell(monitor).cget("text"), "Running 0m")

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
        self.assertIn("plan", self.popen.calls[0][0])

    def test_auto_mode_can_be_started(self):
        write(self.tmp / ".env", "RELAY_DIR=_relay\nCLAUDE_PERMISSION_MODE=auto\n")
        self.start()._buttons[0].invoke()
        args = self.popen.calls[0][0]
        self.assertEqual(args[args.index("--permission-mode") + 1], "auto")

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
        self.assertEqual(self.run_cell(monitor).cget("text"), "Suspended")
        monitor._buttons[0].invoke()
        self.assertEqual(self.run_cell(monitor).cget("text"), "Running 0m")
        normal = self.run_cell(monitor).cget("fg")
        self.popen.processes[0].exit(2)
        monitor.check()
        self.assertRegex(self.run_cell(monitor).cget("text"),
                         r"^Failed \d\d:\d\d$")
        self.assertNotEqual(self.run_cell(monitor).cget("fg"), normal)
        monitor._buttons[0].invoke()
        write(self.inbox, "status: done\n\nbody\n")
        self.popen.processes[1].exit(0)
        monitor.check()
        self.assertRegex(self.run_cell(monitor).cget("text"), r"^Complete \d\d:\d\d$")
        self.assertEqual(self.run_cell(monitor).cget("fg"), normal)

    def test_the_end_of_a_run_shows_without_waiting_for_a_check(self):
        monitor = self.start()
        monitor._buttons[0].invoke()
        write(self.inbox, "status: done\n\nbody\n")
        self.popen.processes[0].exit(0)
        deadline = time.monotonic() + 5
        while "Complete" not in self.run_cell(monitor).cget("text"):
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
        self.assertRegex(self.run_cell(monitor).cget("text"), r"^Stopped \d\d:\d\d$")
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


class ProjectWindowTest(WindowTest):
    """Two projects, A and B, each with a session named _s. Dialogs are test doubles."""

    def setUp(self):
        super().setUp()
        self.popen = FakePopen()
        self.asked = []
        self.answers = []  # for askyesno, in order; True when it runs out
        self.shown = []  # showerror, showinfo and show_line
        self.work = self.checkout("work_new")  # no session uses this one
        for name in ("a", "b"):
            session = self.tmp / name / "_relay" / "_s"
            write(session / "to_builder" / "0001_architect_to_s.md", "status: new\n\n")
            write(session / "STATE.md",
                  f"session_name: {name}1\nwork_folder: {self.checkout('work_' + name)}\n\n")
        self.patch(rm.messagebox, "askyesno", self.ask)
        for dialog in ("showerror", "showinfo"):
            self.patch(rm.messagebox, dialog,
                       lambda title, text, **kw: self.shown.append(text))
        self.patch(rm.dialogs, "show_line",
                   lambda parent, title, text, line: self.shown.append((text, line)))

    def checkout(self, name):
        """A folder that looks like a git checkout, on a branch with the same name."""
        write(self.tmp / name / ".git" / "HEAD", f"ref: refs/heads/{name}\n")
        return self.tmp / name

    def patch(self, owner, name, new):
        patcher = mock.patch.object(owner, name, new)
        patcher.start()
        self.addCleanup(patcher.stop)

    def ask(self, title, text, **kwargs):
        self.asked.append(text)
        return self.answers.pop(0) if self.answers else True

    def choose(self, folder, name=None):
        self.patch(rm.filedialog, "askdirectory", lambda **kw: Path(folder).as_posix())
        self.patch(rm.simpledialog, "askstring",
                   lambda title, prompt, initialvalue="", **kw: name or initialvalue)

    def two_projects(self):
        write(self.tmp / "projects.json", json.dumps(
            [{"name": "A", "relay_dir": "a/_relay"}, {"name": "B", "relay_dir": "b/_relay"}]))

    def start(self):
        launcher = rl.Launcher(self.tmp / "launch_log.txt", self.tmp / "logs",
                               popen=self.popen)
        return self.open_window(launcher=launcher)

    def switch(self, monitor, name):
        monitor.project_box.set(name)
        monitor.project_box.event_generate("<<ComboboxSelected>>")

    def run_text(self, monitor):
        return monitor._rows[0][rm.RUN_COL].cget("text")


class SwitchTests(ProjectWindowTest):
    def test_env_only_set_up_is_one_default_project(self):
        self.set_relay_dir("a/_relay")
        monitor = self.start()
        self.assertEqual(monitor.project_box["values"], ("default",))
        self.assertEqual(monitor.project_box.get(), "default")
        self.assertEqual(len(monitor._rows), 1)
        self.assertFalse((self.tmp / "projects.json").exists())

    def test_switching_scans_at_once_and_is_remembered(self):
        self.two_projects()
        write(self.tmp / "b" / "_relay" / "_t" / "to_builder" / "0001_x.md", "status: new\n\n")
        monitor = self.start()
        self.assertEqual((monitor.project_box.get(), len(monitor._rows)), ("A", 1))
        self.switch(monitor, "B")
        self.assertEqual(len(monitor._rows), 2)
        self.assertEqual(self.start().project_box.get(), "B")

    def test_a_run_in_another_project_is_kept(self):
        self.two_projects()
        monitor = self.start()
        monitor._buttons[0].invoke()
        self.assertEqual(self.run_text(monitor), "Running 0m")

        self.switch(monitor, "B")  # its session folder has the same name
        self.assertEqual(self.run_text(monitor), "Suspended")
        self.assertTrue(monitor._stop_buttons[0].instate(["disabled"]))
        monitor._buttons[0].invoke()
        self.assertEqual([c[0][c[0].index("--resume") + 1] for c in self.popen.calls],
                         ["a1", "b1"])
        self.popen.processes[1].exit(0)

        self.switch(monitor, "A")
        self.assertEqual(self.run_text(monitor), "Running 0m")
        monitor._stop_buttons[0].invoke()
        self.assertTrue(list((self.tmp / "logs").glob("a1_*.close")))
        self.assertEqual(list((self.tmp / "logs").glob("b1_*.close")), [])

    def test_switching_to_an_unreadable_relay_leaves_no_old_rows(self):
        write(self.tmp / "projects.json", json.dumps(
            [{"name": "A", "relay_dir": "a/_relay"}, {"name": "Gone", "relay_dir": "gone"}]))
        monitor = self.start()
        self.switch(monitor, "Gone")
        self.assertEqual(monitor._rows, [])
        for part in (str(self.tmp / "gone"), "projects.json"):
            self.assertIn(part, monitor.message.cget("text"))

    def test_switching_does_not_ring_for_messages_already_there(self):
        self.two_projects()
        rings = []
        self.root.bell = lambda: rings.append(1)
        report = self.tmp / "b" / "_relay" / "_s" / "to_architect"
        write(report / "0001_s_to_architect.md", stop_report())
        monitor = self.start()
        self.switch(monitor, "B")
        self.assertEqual(rings, [])
        self.switch(monitor, "A")
        write(report / "0002_s_to_architect.md", stop_report())
        self.switch(monitor, "B")
        self.assertEqual(rings, [1])

    def test_broken_registry_is_shown(self):
        write(self.tmp / "projects.json", "{not json")
        self.set_relay_dir("a/_relay")
        monitor = self.start()
        self.assertEqual(len(monitor._rows), 1)
        self.assertIn("projects.json", monitor.message.cget("text"))


class AddRelayTests(ProjectWindowTest):
    def names(self, monitor):
        return monitor.project_box["values"], monitor.project_box.get()

    def test_add_existing_relay_keeps_the_env_project(self):
        self.set_relay_dir("a/_relay")
        monitor = self.start()
        self.choose(self.tmp / "b" / "_relay")
        monitor._add_existing_relay()
        self.assertEqual(self.names(monitor), (("default", "b"), "b"))

    def test_folder_without_a_relay_is_refused(self):
        self.set_relay_dir("a/_relay")
        monitor = self.start()
        (self.tmp / "empty").mkdir()
        self.choose(self.tmp / "empty")
        monitor._add_existing_relay()
        self.assertIn("ROUTING.md", self.shown[0])
        self.assertFalse((self.tmp / "projects.json").exists())

    def test_relay_already_in_the_list_is_only_switched_to(self):
        self.two_projects()
        before = (self.tmp / "projects.json").read_text(encoding="utf-8")
        monitor = self.start()
        self.choose(self.tmp / "b")
        monitor._add_existing_relay()
        self.assertEqual(self.names(monitor), (("A", "B"), "B"))
        self.assertEqual((self.tmp / "projects.json").read_text(encoding="utf-8"), before)

    def test_new_relay(self):
        self.set_relay_dir("a/_relay")
        monitor = self.start()
        project = self.tmp / "new project"
        (project / ".git").mkdir(parents=True)
        self.choose(project, name="New one")
        monitor._new_relay()
        relay = project / "_relay"
        self.assertEqual(sorted(p.name for p in relay.iterdir()),
                         ["ARCHITECT.md", "ARCHITECT_STATE.md", "ROUTING.md"])
        self.assertEqual((project / ".gitignore").read_text(encoding="utf-8"), "_relay/*/\n")
        self.assertIn(str(relay), self.asked[0])
        self.assertIn("\n_relay/*/\n", self.asked[1])
        self.assertEqual(self.names(monitor), (("default", "New one"), "New one"))
        saved = json.loads((self.tmp / "projects.json").read_text(encoding="utf-8"))
        self.assertEqual(saved[1]["repo_dir"], str(project))
        self.assertEqual(self.shown[-1][1],
                         f'Read {relay / "ARCHITECT.md"} and follow its "First time" steps.')

    def test_new_relay_outside_git_skips_gitignore_and_says_so(self):
        monitor = self.start()
        (self.tmp / "plain").mkdir()
        self.choose(self.tmp / "plain")
        monitor._new_relay()
        self.assertEqual(len(self.asked), 1)
        self.assertIn("isn't a git repository", self.shown[-1][0])
        self.assertFalse((self.tmp / "plain" / ".gitignore").exists())

    def test_saying_no_creates_nothing(self):
        monitor = self.start()
        project = self.tmp / "new"
        (project / ".git").mkdir(parents=True)
        self.choose(project)
        self.answers = [False]
        monitor._new_relay()
        self.assertEqual([p.name for p in project.iterdir()], [".git"])
        self.answers = [True, False]  # yes to the relay, no to .gitignore
        monitor._new_relay()
        self.assertEqual(sorted(p.name for p in project.iterdir()), [".git", "_relay"])

    def test_existing_relay_is_offered_for_registering_instead(self):
        monitor = self.start()
        self.choose(self.tmp / "a")
        monitor._new_relay()
        self.assertIn("already", self.asked[0])
        self.assertEqual(self.names(monitor), (("a",), "a"))
        self.assertEqual([p.name for p in (self.tmp / "a" / "_relay").iterdir()], ["_s"])

    def test_new_relay_is_not_started_with_a_broken_registry(self):
        write(self.tmp / "projects.json", "{not json")
        monitor = self.start()
        (self.tmp / "new").mkdir()
        self.choose(self.tmp / "new")
        monitor._new_relay()
        self.assertIn("projects.json", self.shown[0])
        self.assertEqual(list((self.tmp / "new").iterdir()), [])


class NewSessionWindowTests(ProjectWindowTest):
    def open_dialog(self, monitor, *fields):
        """Run the real dialog: fill in the fields and click Create once."""
        def run(dialog):
            for var, value in zip((dialog.folder, dialog.session_name, dialog.work_folder),
                                  fields):
                var.set(value)
            dialog.create_button.invoke()
            self.error = dialog.error.cget("text") if dialog.winfo_exists() else None
            if dialog.winfo_exists():
                dialog.destroy()
        self.patch(rm.dialogs.NewSessionDialog, "run", run)
        monitor._new_session()

    def test_creates_the_session_in_the_current_project(self):
        self.two_projects()
        monitor = self.start()
        self.switch(monitor, "B")
        self.open_dialog(monitor, "_docs_session", "docs-1", self.work.as_posix())
        self.assertIn("_docs_session", self.asked[0])
        self.assertTrue((self.tmp / "b" / "_relay" / "_docs_session" / "to_builder").is_dir())
        self.assertFalse((self.tmp / "a" / "_relay" / "_docs_session").exists())
        self.assertEqual(monitor._rows[0][0].cget("text"), "_docs_session")
        self.assertTrue(self.shown[-1][1].startswith("| `_docs_session` ("))
        self.assertIn(f"work_folder: {self.work}\n",
                      (self.tmp / "b" / "_relay" / "_docs_session" / "STATE.md")
                      .read_text(encoding="utf-8"))

    def test_empty_id_makes_a_session_that_the_first_start_creates(self):
        self.two_projects()
        monitor = self.start()
        self.open_dialog(monitor, "_docs_session", "", str(self.work))
        session = self.tmp / "a" / "_relay" / "_docs_session"
        session_id = rl.read_state(session / "STATE.md")["session_name"]
        write(session / "to_builder" / "0001_architect_to_docs.md", "status: new\n\n")
        monitor.check()
        monitor._buttons[0].invoke()
        args = self.popen.calls[0][0]
        self.assertEqual(args[args.index("--session-id") + 1], session_id)

    def test_the_id_field_says_it_is_optional(self):
        self.assertEqual(rm.dialogs.SESSION_HINT,
                         "Leave empty for a new Claude session. Fill in only to connect a "
                         "session that already exists.")

    def test_problem_is_shown_and_nothing_is_created(self):
        self.two_projects()
        monitor = self.start()
        self.open_dialog(monitor, "docs", "docs-1", str(self.work))
        self.assertIn("Folder name", self.error)
        self.assertEqual(self.asked, [])
        self.answers = [False]
        self.open_dialog(monitor, "_docs_session", "docs-1", str(self.work))
        self.assertEqual([p.name for p in (self.tmp / "a" / "_relay").iterdir()], ["_s"])

    def test_the_confirmation_names_the_branch(self):
        self.two_projects()
        self.open_dialog(self.start(), "_docs_session", "", str(self.work))
        self.assertIn(f"{self.work}   (branch: work_new)", self.asked[0])

    def test_a_bad_or_shared_work_folder_is_refused_before_anything_is_asked(self):
        self.two_projects()
        monitor = self.start()
        for folder, reason in (
                (self.tmp, "has no .git"),
                (self.tmp / "work_a", "already the work folder of _s in project A."),
                (self.tmp / "work_b", "already the work folder of _s in project B.")):
            with self.subTest(folder=folder):
                self.open_dialog(monitor, "_docs_session", "", str(folder))
                self.assertIn(reason, self.error)
        self.assertEqual(self.asked, [])
        self.assertEqual([p.name for p in (self.tmp / "a" / "_relay").iterdir()], ["_s"])
        self.assertFalse((self.tmp / "sessions_started.json").exists())

    def test_a_relay_that_cannot_be_read_is_noted_but_does_not_block(self):
        write(self.tmp / "projects.json", json.dumps(
            [{"name": "A", "relay_dir": "a/_relay"}, {"name": "Gone", "relay_dir": "gone"}]))
        self.open_dialog(self.start(), "_docs_session", "", str(self.work))
        self.assertIn("The relay of Gone can't be read", self.asked[0])
        self.assertTrue((self.tmp / "a" / "_relay" / "_docs_session").is_dir())

    def test_browse_shows_the_branch_or_the_problem_at_once(self):
        shown = []

        def run(dialog):
            for folder in (self.work, self.tmp):
                self.choose(folder)
                dialog.browse_button.invoke()
                self.assertEqual(dialog.work_folder.get(), str(folder))
                shown.append((dialog.folder_result.cget("text"),
                              str(dialog.folder_result.cget("foreground"))))
            dialog.work_folder.set("something else")  # typed: the old result is gone
            shown.append(dialog.folder_result.cget("text"))
            dialog.destroy()
        self.patch(rm.dialogs.NewSessionDialog, "run", run)
        self.two_projects()
        self.start()._new_session()
        (good, good_fg), (bad, bad_fg), typed = shown
        self.assertEqual(good, "Branch: work_new")
        self.assertTrue(bad.startswith(f"{self.tmp} isn't a git checkout"))
        self.assertEqual(bad_fg, rm.dialogs.ERROR_FG)
        self.assertNotEqual(good_fg, bad_fg)
        self.assertEqual(typed, "")

    def test_without_a_relay_it_says_so(self):
        monitor = self.start()
        monitor._new_session()
        self.assertIn("relay", self.shown[0])


class PreflightPanelTests(ProjectWindowTest):
    def setUp(self):
        super().setUp()
        self.relay = self.tmp / "a" / "_relay"
        write(self.relay / "_a" / "to_builder" / "0003_architect_to_a.md", "status: done\n\n")
        write(self.relay / "_s" / "to_builder" / "0002_architect_to_s.md",
              "from: architect\nsent: now\ntype: note\nre: plan 2\nstatus: new\n\nDo it.\n")
        self.two_projects()

    def panel(self, monitor):
        return (monitor.job_label.cget("text"), monitor.job_body.get("1.0", "end-1c"),
                monitor.details_label.cget("text"))

    def click(self, label):
        # A hidden window gets no mouse events, so show it, but fully transparent.
        self.root.overrideredirect(True)
        self.root.attributes("-alpha", 0)
        self.root.deiconify()
        self.root.update()
        label.event_generate("<Button-1>")

    def test_first_waiting_job_is_selected_by_default(self):
        job, body, details = self.panel(self.start())  # rows: _a (nothing waiting), _s
        self.assertEqual(job, "_s: #0002   from: architect   sent: now   type: note   re: plan 2")
        self.assertEqual(body, "Do it.")
        self.assertIn(f"Where: {self.tmp / 'work_a'}   (branch: work_a)", details)
        self.assertIn("Mode: acceptEdits", details)
        self.assertNotIn("Tools:", details)

    def test_auto_answer_is_shown(self):
        monitor = self.start()
        self.assertIn("Auto-answer: on", self.panel(monitor)[2])  # the default
        write(self.tmp / ".env", "AUTO_ANSWER=off\n")
        monitor.check()
        self.assertIn("Auto-answer: off", self.panel(monitor)[2])

    def test_start_uses_the_auto_answer_setting(self):
        for text, expected in (("", True), ("AUTO_ANSWER=on\n", True),
                               ("AUTO_ANSWER=off\n", False)):
            with self.subTest(text=text):
                write(self.tmp / ".env", text)
                self.popen.calls.clear()
                monitor = self.start()
                monitor._buttons[1].invoke()
                [(args, _)] = self.popen.calls
                self.assertEqual("AskUserQuestion" in args, expected)
                self.assertEqual(rl.AUTO_ANSWER_PROMPT in args[-1], expected)

    def test_wrong_auto_answer_value_disables_start(self):
        write(self.tmp / ".env", "AUTO_ANSWER=no\n")
        monitor = self.start()
        self.assertTrue(monitor._buttons[1].instate(["disabled"]))
        self.assertIn("AUTO_ANSWER is no", monitor._tooltips[1].text)
        self.assertIn("Auto-answer: no (not allowed)", self.panel(monitor)[2])

    def test_click_selects_a_row_and_checks_keep_it(self):
        monitor = self.start()
        self.click(monitor._rows[0][3])
        for _ in range(2):
            job, body, details = self.panel(monitor)
            self.assertEqual((job, body), ("_a: Nothing waiting", ""))
            self.assertIn("no work_folder in STATE.md", details)
            monitor.check()

    def test_switching_projects_selects_again(self):
        monitor = self.start()
        self.click(monitor._rows[0][0])
        self.assertTrue(self.panel(monitor)[0].startswith("_a: "))
        self.switch(monitor, "B")
        self.assertTrue(self.panel(monitor)[0].startswith("_s: #0001"))

    def test_tools_line(self):
        write(self.relay / "_s" / "to_builder" / "0004_architect_to_s.md",
              "status: new\ntools: git, pytest\n\n")
        self.assertIn("Tools: git, pytest", self.panel(self.start())[2])

    def set_work_folder(self, folder, session="_s"):
        write(self.relay / session / "STATE.md",
              f"session_name: {session}1\nwork_folder: {folder}\n\n")

    def folder_warning(self, monitor):
        """The text of the warning, or None if it isn't shown."""
        label = monitor.folder_label
        return label.cget("text") if label.winfo_manager() else None

    def test_a_good_work_folder_gives_no_warning(self):
        monitor = self.start()
        self.assertIsNone(self.folder_warning(monitor))
        self.assertFalse(monitor._buttons[1].instate(["disabled"]))

    def test_a_bad_or_shared_work_folder_disables_start_and_says_why(self):
        monitor = self.start()
        for folder, reason in (
                (self.tmp, f"{self.tmp} isn't a git checkout: it has no .git."),
                (self.tmp / "gone", f"{self.tmp / 'gone'} isn't a folder that exists."),
                (self.tmp / "work_b",
                 f"{self.tmp / 'work_b'} is already the work folder of _s in project B.")):
            with self.subTest(folder=folder):
                self.set_work_folder(folder)
                monitor.check()
                self.assertTrue(monitor._buttons[1].instate(["disabled"]))
                self.assertIn(reason, monitor._tooltips[1].text)
                self.assertTrue(self.folder_warning(monitor).startswith(reason))
                self.assertEqual(str(monitor.folder_label.cget("foreground")), rm.DOT_ERROR)
        self.set_work_folder(self.tmp / "work_a")
        monitor.check()
        self.assertIsNone(self.folder_warning(monitor))
        self.assertFalse(monitor._buttons[1].instate(["disabled"]))

    def test_two_sessions_in_one_folder_can_both_not_start(self):
        self.set_work_folder(self.tmp / "work_a", "_a")
        write(self.relay / "_a" / "to_builder" / "0004_architect_to_a.md", "status: new\n\n")
        monitor = self.start()
        for i, other in enumerate(("_s", "_a")):
            self.assertTrue(monitor._buttons[i].instate(["disabled"]))
            self.assertIn(f"work folder of {other} in project A", monitor._tooltips[i].text)

    def test_a_work_folder_that_went_bad_since_the_last_check_is_not_started(self):
        for folder, reason in ((self.tmp, "has no .git"), (self.tmp / "work_b", "project B")):
            with self.subTest(folder=folder):
                self.set_work_folder(self.tmp / "work_a")
                monitor = self.start()
                self.set_work_folder(folder)
                monitor._buttons[1].invoke()  # still enabled from the last check
                self.assertEqual(self.popen.calls, [])
                self.assertIn(reason, monitor.message.cget("text"))
                self.assertIn(reason, self.folder_warning(monitor))

    def test_a_relay_that_cannot_be_read_is_noted_but_does_not_block(self):
        write(self.tmp / "projects.json", json.dumps(
            [{"name": "A", "relay_dir": "a/_relay"}, {"name": "Gone", "relay_dir": "gone"}]))
        monitor = self.start()
        self.assertIn("The relay of Gone can't be read", self.panel(monitor)[2])
        self.assertIsNone(self.folder_warning(monitor))
        monitor._buttons[1].invoke()
        self.assertEqual(len(self.popen.calls), 1)

    def test_no_sessions(self):
        (self.tmp / "empty").mkdir()
        write(self.tmp / "projects.json", json.dumps([{"name": "E", "relay_dir": "empty"}]))
        self.assertEqual(self.panel(self.start()), ("No session selected", "", ""))

    def test_reminder_replaces_the_old_warning(self):
        self.assertEqual(self.start().reminder_label.cget("text"),
                         "Make sure this session isn't open anywhere else (your editor or "
                         "another terminal).")


class StartFreshTests(ProjectWindowTest):
    def setUp(self):
        super().setUp()
        self.two_projects()
        self.state_file = self.tmp / "a" / "_relay" / "_s" / "STATE.md"
        self.before = self.state_file.read_bytes()

    def offered(self, monitor):
        return bool(monitor.fresh_button.winfo_manager())

    def run_ends(self, monitor, code):
        monitor._buttons[0].invoke()
        self.popen.processes[-1].exit(code)
        monitor.check()

    def test_is_offered_only_when_the_session_is_gone(self):
        monitor = self.start()
        self.assertFalse(self.offered(monitor))
        self.run_ends(monitor, 1)
        self.assertFalse(self.offered(monitor))
        self.run_ends(monitor, rl.SESSION_GONE)
        self.assertTrue(self.run_text(monitor).startswith("Failed"))
        self.assertTrue(self.offered(monitor))
        self.switch(monitor, "B")
        self.assertFalse(self.offered(monitor))
        self.switch(monitor, "A")
        self.assertTrue(self.offered(monitor))
        self.assertEqual(self.state_file.read_bytes(), self.before)

    def test_after_a_yes_the_next_start_creates_a_new_session(self):
        monitor = self.start()
        self.run_ends(monitor, rl.SESSION_GONE)
        monitor.fresh_button.invoke()
        self.assertIn(str(self.state_file), self.asked[0])
        new = rl.read_state(self.state_file)["session_name"]
        self.assertEqual(self.state_file.read_bytes(),
                         self.before.replace(b"a1", new.encode(), 1))
        self.assertFalse(self.offered(monitor))
        self.assertEqual(len(self.popen.calls), 1)  # nothing is started yet
        monitor._buttons[0].invoke()
        args = self.popen.calls[1][0]
        self.assertEqual(args[args.index("--session-id") + 1], new)

    def test_after_a_no_nothing_changes(self):
        monitor = self.start()
        self.run_ends(monitor, rl.SESSION_GONE)
        self.answers = [False]
        monitor.fresh_button.invoke()
        self.assertEqual(self.state_file.read_bytes(), self.before)
        self.assertFalse((self.tmp / "sessions_started.json").exists())
        self.assertTrue(self.offered(monitor))

    def test_a_failure_is_shown(self):
        monitor = self.start()
        self.run_ends(monitor, rl.SESSION_GONE)
        with mock.patch.object(rm.relay_create, "start_fresh", side_effect=OSError("in use")):
            monitor.fresh_button.invoke()
        self.assertIn("in use", monitor.message.cget("text"))


class ArchitectButtonTests(ProjectWindowTest):
    ID = "6f1c2d3e-4a5b-4c6d-8e7f-0123456789ab"

    def project(self, **fields):
        write(self.tmp / "projects.json", json.dumps(
            [{"name": "A", "relay_dir": "a/_relay", "repo_dir": "a", **fields}]))

    def saved(self):
        return json.loads((self.tmp / "projects.json").read_text(encoding="utf-8"))[0]

    def state(self, monitor):
        button = monitor.architect_button
        return button.cget("text"), not button.instate(["disabled"])

    def test_needs_a_repo_dir_that_exists(self):
        self.two_projects()
        monitor = self.start()
        self.assertEqual(self.state(monitor), ("Architect", False))
        self.assertIn("repo_dir", monitor.architect_tooltip.text)
        self.project(repo_dir="gone")
        monitor.check()
        self.assertFalse(self.state(monitor)[1])
        self.project()
        monitor.check()
        self.assertEqual(self.state(monitor), ("Architect", True))

    def test_set_up_saves_a_new_uuid_and_starts_nothing(self):
        self.project()
        write(self.tmp / "a" / "prompt.md", "x")
        monitor = self.start()

        def run(dialog):
            self.assertEqual(dialog.name.get(), "A-architect")
            self.assertEqual(dialog.mode.get(), "default")
            dialog.mode.set("plan")
            dialog.prompt_file.set("a/prompt.md")  # relative to projects.json
            dialog.save_button.invoke()
        self.patch(rm.dialogs.ArchitectDialog, "run", run)
        monitor.architect_button.invoke()
        saved = self.saved()
        self.assertEqual(str(uuid.UUID(saved["architect_session_id"], version=4)),
                         saved["architect_session_id"])
        self.assertEqual(saved["architect_prompt_file"], str(self.tmp / "a" / "prompt.md"))
        self.assertEqual((saved["architect_name"], saved["architect_mode"],
                          saved["architect_started"]), ("A-architect", "plan", False))
        self.assertEqual(self.popen.calls, [])

    def test_set_up_shows_a_problem_and_saves_nothing(self):
        self.project()
        monitor = self.start()

        def run(dialog):
            dialog.prompt_file.set(str(self.tmp / "gone.md"))
            dialog.save_button.invoke()
            self.assertIn("gone.md", dialog.error.cget("text"))
            dialog.destroy()
        self.patch(rm.dialogs.ArchitectDialog, "run", run)
        monitor.architect_button.invoke()
        self.assertNotIn("architect_session_id", self.saved())

    def test_first_launch_then_resume(self):
        self.project(architect_session_id=self.ID)
        monitor = self.start()
        monitor.architect_button.invoke()
        self.assertEqual(self.popen.calls[0][1]["cwd"], str(self.tmp / "a"))
        self.assertIn("--session-id", self.popen.calls[0][0])
        self.assertIs(self.saved()["architect_started"], True)
        self.assertEqual(self.state(monitor), ("Architect running", False))
        self.assertEqual(monitor.message.cget("text"), "")
        monitor.architect_button.invoke()
        self.assertEqual(len(self.popen.calls), 1)

        self.popen.processes[0].exit(0)
        monitor.check()
        self.assertEqual(self.state(monitor), ("Architect", True))
        monitor.architect_button.invoke()
        self.assertIn("--resume", self.popen.calls[1][0])
        self.assertEqual(self.asked, [])

    def test_running_belongs_to_its_project(self):
        write(self.tmp / "projects.json", json.dumps(
            [{"name": "A", "relay_dir": "a/_relay", "repo_dir": "a",
              "architect_session_id": self.ID},
             {"name": "B", "relay_dir": "b/_relay", "repo_dir": "b"}]))
        monitor = self.start()
        monitor.architect_button.invoke()
        self.switch(monitor, "B")
        self.assertEqual(self.state(monitor), ("Architect", True))
        self.switch(monitor, "A")
        self.assertEqual(self.state(monitor), ("Architect running", False))

    def test_invalid_settings_are_refused(self):
        for fields in ({"architect_session_id": "nonsense"},
                       {"architect_session_id": self.ID,
                        "architect_mode": "bypassPermissions"}):
            with self.subTest(fields=fields):
                self.project(**fields)
                monitor = self.start()
                monitor.architect_button.invoke()
                self.assertEqual(self.popen.calls, [])
                self.assertIn("architect_", monitor.message.cget("text"))
                self.assertNotIn("architect_started", self.saved())

    def test_window_that_ends_with_an_error_is_explained(self):
        self.project(architect_session_id=self.ID, architect_started=True)
        monitor = self.start()
        monitor.architect_button.invoke()
        self.popen.processes[0].exit(1)
        deadline = time.monotonic() + 5
        while "architect_started" not in monitor.message.cget("text"):
            self.assertLess(time.monotonic(), deadline, "not explained")
            self.root.update()
            time.sleep(0.02)


if __name__ == "__main__":
    unittest.main()
