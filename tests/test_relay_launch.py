"""Tests for the Start button's logic. Nothing is really launched: the process
start is replaced by a test double. They use temporary folders only."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relay_core as rc  # noqa: E402
import relay_folders as rf  # noqa: E402
import relay_launch as rl  # noqa: E402
import stop_hook  # noqa: E402


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class FakeProcess:
    """Stands in for a Popen object: running until exit() is called."""

    def __init__(self):
        self.exit_code = None

    def poll(self):
        return self.exit_code

    def exit(self, code=0):
        self.exit_code = code


class FakePopen:
    """Records each start instead of starting anything."""

    def __init__(self, error=None):
        self.calls = []
        self.processes = []
        self.error = error

    def __call__(self, args, **kwargs):
        self.calls.append((args, kwargs))
        if self.error:
            raise self.error
        self.processes.append(FakeProcess())
        return self.processes[-1]


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)


class ReadStateTests(TempDirTest):
    def read(self, text):
        return rl.read_state(write(self.root / "STATE.md", text))

    def test_good_header(self):
        work = str(self.root / "work")  # a full path, so the value has a colon in it
        state = self.read("updated: today\nsession_name: p18-build\n"
                          f"work_folder: {work}\nnote: x\n\nbody\n")
        self.assertEqual(state, {"session_name": "p18-build", "work_folder": work})

    def test_missing_file(self):
        self.assertIsNone(rl.read_state(self.root / "STATE.md"))

    def test_missing_or_empty_fields(self):
        self.assertEqual(self.read("session_name: a\n\nbody\n"),
                         {"session_name": "a", "work_folder": ""})
        self.assertEqual(self.read("work_folder: work\nsession_name:\n\n"),
                         {"session_name": "", "work_folder": "work"})

    def test_body_is_not_read(self):
        self.assertEqual(self.read("note: x\n\nsession_name: a\nwork_folder: work\n"),
                         {"session_name": "", "work_folder": ""})


class SessionNameTests(unittest.TestCase):
    def test_valid(self):
        for name in ("a", "p18_session", "_x", "A-b-9", "x" * 64):
            with self.subTest(name=name):
                self.assertTrue(rl.valid_session_name(name))

    def test_invalid(self):
        for name in ("", "x" * 65, "a b", "a&b", 'a"b', "a;b", "a/b", "a.b", "é", "a\n"):
            with self.subTest(name=name):
                self.assertFalse(rl.valid_session_name(name))

    def test_a_name_that_claude_would_read_as_a_flag_is_invalid(self):
        for name in ("-p", "--dangerously-skip-permissions", "--fork-session"):
            with self.subTest(name=name):
                self.assertFalse(rl.valid_session_name(name))


class StartProblemTests(TempDirTest):
    def setUp(self):
        super().setUp()
        self.relay = self.root / "relay"
        self.work = self.root / "work"
        (self.work / ".git").mkdir(parents=True)

    def session(self, statuses=("new",), name="p18", work=None, state=True):
        for i, status in enumerate(statuses, 1):
            write(self.relay / "_s" / "to_builder" / f"{i:04d}_architect_to_s.md",
                  f"status: {status}\n\nbody\n")
        if state:
            write(self.relay / "_s" / "STATE.md",
                  f"session_name: {name}\nwork_folder: {work or self.work}\n\n")
        [session] = rc.scan_relay(self.relay)
        return session

    def problem(self, session, running=False, mode="acceptEdits", auto_answer="on"):
        state = rl.read_state(self.relay / "_s" / "STATE.md")
        folder_problem = state and rf.checkout_problem(state["work_folder"])
        return rl.start_problem(session, state, folder_problem, running, mode, auto_answer)

    def test_all_conditions_met(self):
        self.assertIsNone(self.problem(self.session()))

    def test_no_state_file(self):
        self.assertIn("STATE.md", self.problem(self.session(state=False)))

    def test_missing_fields_are_named(self):
        session = self.session(state=False)
        path = self.relay / "_s" / "STATE.md"
        write(path, "session_name: a\n\n")
        self.assertIn("work_folder", self.problem(session))
        self.assertNotIn("session_name", self.problem(session))
        write(path, f"work_folder: {self.work}\n\n")
        self.assertIn("session_name", self.problem(session))
        self.assertNotIn("work_folder", self.problem(session))

    def test_invalid_session_name(self):
        self.assertIn("session_name", self.problem(self.session(name="a & calc")))

    def test_work_folder_does_not_exist(self):
        self.assertIn("work_folder", self.problem(self.session(work=self.root / "gone")))

    def test_relative_work_folder_is_refused(self):
        self.assertIn("work_folder", self.problem(self.session(work=".")))

    def test_a_work_folder_problem_is_the_reason(self):
        (self.work / ".git").rmdir()
        self.assertEqual(self.problem(self.session()),
                         f"work_folder in STATE.md: {rf.checkout_problem(str(self.work))}")

    def test_run_still_going(self):
        self.assertIn("still going", self.problem(self.session(), running=True))

    def test_permission_modes(self):
        session = self.session()
        for mode in ("default", "acceptEdits", "plan", "auto"):
            with self.subTest(mode=mode):
                self.assertIsNone(self.problem(session, mode=mode))
        for mode in ("bypassPermissions", "dontAsk", "Auto", "acceptedits", "auto --x"):
            with self.subTest(mode=mode):
                problem = self.problem(session, mode=mode)
                self.assertIn("CLAUDE_PERMISSION_MODE", problem)
                self.assertIn(mode, problem)

    def test_auto_answer_must_be_on_or_off(self):
        session = self.session()
        for value in ("on", "off"):
            self.assertIsNone(self.problem(session, auto_answer=value))
        problem = self.problem(session, auto_answer="no")
        self.assertIn("AUTO_ANSWER is no", problem)

    def test_only_the_latest_message_counts(self):
        self.assertIsNone(self.problem(self.session(("read", "new"))))
        self.assertIn("new message", self.problem(self.session(("new", "read"))))

    def test_latest_status_not_new(self):
        for status in ("read", "done", "banana"):
            with self.subTest(status=status):
                self.assertIn("new message", self.problem(self.session((status,))))

    def test_no_to_builder_folder(self):
        (self.relay / "_s" / "to_architect").mkdir(parents=True)
        self.assertIn("new message", self.problem(self.session(())))


class StartedSessionsTests(TempDirTest):
    """sessions_started.json: which sessions the monitor still has to create."""

    ID = "6f1c2d3e-4a5b-4c6d-8e7f-0123456789ab"
    OTHER = "11111111-2222-4333-8444-555555555555"

    def setUp(self):
        super().setUp()
        self.file = self.root / "sessions_started.json"
        self.sessions = rl.StartedSessions(self.file)

    def test_an_added_session_is_not_started_until_it_is_marked(self):
        self.sessions.add(self.ID)
        self.sessions.add(self.OTHER)
        self.assertFalse(self.sessions.is_started(self.ID))
        self.sessions.mark_started(self.ID)
        self.assertTrue(self.sessions.is_started(self.ID))
        self.assertFalse(rl.StartedSessions(self.file).is_started(self.OTHER))
        self.assertEqual([p.name for p in self.root.iterdir()], [self.file.name])

    def test_a_session_it_does_not_know_counts_as_started(self):
        self.sessions.add(self.ID)
        before = self.file.read_bytes()
        self.assertTrue(self.sessions.is_started("p18"))
        self.sessions.mark_started("p18")  # nothing to remember
        self.assertEqual(self.file.read_bytes(), before)

    def test_missing_or_broken_file_means_every_session_is_started(self):
        self.assertTrue(self.sessions.is_started(self.ID))
        for text in ("", "{not json", "[]", "null", f'["{self.ID}"]', f'{{"{self.ID}": null}}',
                     f'{{"{self.ID}": 0}}'):
            with self.subTest(text=text):
                self.file.write_text(text, encoding="utf-8")
                self.assertTrue(self.sessions.is_started(self.ID))
        self.file.write_bytes(b"\xff\xfe\x00")
        self.assertTrue(self.sessions.is_started(self.ID))
        self.file.unlink()
        self.file.mkdir()  # can't be read at all
        self.assertTrue(self.sessions.is_started(self.ID))

    def test_a_new_session_can_be_added_to_a_broken_file(self):
        self.file.write_text("{not json", encoding="utf-8")
        self.sessions.add(self.ID)
        self.assertFalse(self.sessions.is_started(self.ID))


class LauncherTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.popen = FakePopen()
        self.log = self.root / "launch_log.txt"
        self.logs = self.root / "logs"
        self.launcher = rl.Launcher(self.log, self.logs, popen=self.popen)

    def start(self, folder="_s", name="p18", work="work dir", mode="acceptEdits", **kwargs):
        return self.launcher.start(folder, name, work, mode, **kwargs)


class LauncherTests(LauncherTest):
    ID = "6f1c2d3e-4a5b-4c6d-8e7f-0123456789ab"
    # Positions in the command: after "-File" and the script come the title, the
    # settings file and the close file, and then everything for claude.
    TITLE, SETTINGS, CLOSE, CLAUDE_ARGS = range(6, 10)

    def test_exact_command_folder_and_window(self):
        at = time.mktime((2026, 1, 31, 14, 32, 5, 0, 0, -1))
        with mock.patch.object(rl.time, "time", return_value=at):
            self.assertTrue(self.start(mode="plan"))
        [(args, kwargs)] = self.popen.calls
        run = str(self.logs / "p18_2026-01-31_143205")
        self.assertEqual(args, [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(Path(rl.__file__).resolve().parent / "session_window.ps1"),
            "Relay: _s", run + ".json", run + ".close",
            "--resume", "p18", "--permission-mode", "plan",
            "--settings", run + ".json", rl.start_message("_s", False)])
        self.assertEqual(kwargs, {"cwd": "work dir",
                                  "creationflags": subprocess.CREATE_NEW_CONSOLE})

    def test_exact_command_with_auto_answer(self):
        at = time.mktime((2026, 1, 31, 14, 32, 5, 0, 0, -1))
        with mock.patch.object(rl.time, "time", return_value=at):
            self.start(mode="plan", auto_answer=True)
        run = str(self.logs / "p18_2026-01-31_143205")
        self.assertEqual(self.popen.calls[0][0], [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(Path(rl.__file__).resolve().parent / "session_window.ps1"),
            "Relay: _s", run + ".json", run + ".close",
            "--resume", "p18", "--permission-mode", "plan",
            "--disallowedTools", "AskUserQuestion",
            "--settings", run + ".json", rl.start_message("_s", True)])

    def test_first_start_creates_the_session_and_the_next_resumes_it(self):
        folder = str(self.root / "_relay" / "_docs_session")
        for started, expected in (
                (False, ["--session-id", self.ID, "-n", "_docs_session"]),
                (True, ["--resume", self.ID])):
            for auto_answer in (False, True):
                with self.subTest(started=started, auto_answer=auto_answer):
                    self.start(folder=folder, name=self.ID, mode="plan",
                               started=started, auto_answer=auto_answer)
                    self.popen.processes[-1].exit()
                    claude_args = self.popen.calls[-1][0][self.CLAUDE_ARGS:]
                    question = ["--disallowedTools", "AskUserQuestion"] if auto_answer else []
                    self.assertEqual(
                        claude_args[:-2],
                        expected + ["--permission-mode", "plan"] + question + ["--settings"])
                    self.assertEqual(claude_args[-1], rl.start_message(folder, auto_answer))

    def test_only_a_uuid_can_be_created(self):
        with self.assertRaises(ValueError):
            self.start(name="p18", started=False)
        self.assertEqual(self.popen.calls, [])

    def test_start_message_names_the_rules_and_the_state_file(self):
        relay = self.root / "my relay"
        folder = str(relay / "_docs_session")
        rules = (f"First read {relay / 'ROUTING.md'} and your "
                 f"{relay / '_docs_session' / 'STATE.md'}. ")
        self.assertEqual(rl.start_message(folder, False), rules + rl.PROMPT)
        self.assertEqual(rl.start_message(folder, True),
                         f"{rules}{rl.PROMPT} {rl.AUTO_ANSWER_PROMPT}")
        self.assertNotIn('"', rl.start_message(folder, True))

    def test_start_message_has_the_two_message_rules(self):
        for auto_answer in (False, True):
            message = rl.start_message("_s", auto_answer)
            self.assertIn(
                "Mark a to_builder message read as soon as you start acting on it, and done "
                "when that work is finished. Before you end the run, check your to_builder "
                "folder again and handle any new message that arrived while you were working.",
                message)
            self.assertNotIn('"', message)

    def test_window_script_passes_on_the_arguments_it_is_given(self):
        script = (Path(rl.__file__).parent / "session_window.ps1").read_text("utf-8")
        self.assertIn("$Title, $Settings, $Close, $ClaudeArgs = $args", script)
        self.assertIn("Start-Process claude -ArgumentList $quoted", script)
        self.assertNotIn("'--resume', $", script)

    def test_auto_answer_instruction(self):
        text = rl.AUTO_ANSWER_PROMPT
        self.assertTrue(text.startswith("Nobody can answer questions during this run."))
        self.assertIn("under a heading Decided without you", text)
        self.assertIn("This does not apply to the gates in your project rules", text)
        self.assertNotIn('"', text)

    def test_auto_answer_is_passed_to_the_hook(self):
        self.start(auto_answer=True)
        args = self.popen.calls[0][0]
        settings = Path(args[self.SETTINGS]).read_text(encoding="utf-8")
        [hook] = json.loads(settings)["hooks"]["Stop"][0]["hooks"]
        self.assertEqual(hook["args"][2:], [args[self.CLOSE], "auto-answer",
                                            os.path.join("_s", "to_builder")])

    def test_the_hook_gets_the_full_path_of_the_inbox(self):
        folder = self.root / "my relay" / "_docs_session"
        for auto_answer in (False, True):
            with self.subTest(auto_answer=auto_answer):
                self.start(folder=str(folder), auto_answer=auto_answer)
                self.popen.processes[-1].exit()
                settings = Path(self.popen.calls[-1][0][self.SETTINGS])
                data = json.loads(settings.read_text(encoding="utf-8"))
                args = data["hooks"]["Stop"][0]["hooks"][0]["args"]
                self.assertEqual(stop_hook.parse_args(args[1:])[2:],
                                 (auto_answer, str(folder / "to_builder")))

    def test_window_title_has_only_the_folder_name(self):
        self.start(folder=str(self.root / "_relay" / "_docs_session"))
        args = self.popen.calls[0][0]
        self.assertEqual(args[self.TITLE], "Relay: _docs_session")

    def test_instruction(self):
        self.assertTrue(rl.PROMPT.startswith("check your relay inbox."))
        self.assertIn("Stop only at the gates in your project rules", rl.PROMPT)
        self.assertIn("write to the architect in your to_architect folder", rl.PROMPT)
        self.assertIn("If there is nothing new, you are finished.", rl.PROMPT)
        self.assertIn(rl.DONE_LINE, rl.PROMPT)
        self.assertNotIn('"', rl.PROMPT)  # PowerShell would lose a double quote

    def test_settings_file_only_adds_the_end_of_turn_hook(self):
        self.start()
        args = self.popen.calls[0][0]
        settings = args[self.SETTINGS]
        close = args[self.CLOSE]
        data = json.loads(Path(settings).read_text(encoding="utf-8"))
        hook = {"type": "command", "command": rl.python_exe(),
                "args": [str(Path(rl.__file__).resolve().parent / "stop_hook.py"),
                         str(Path(close).with_suffix(".txt")), close,
                         os.path.join("_s", "to_builder")]}
        self.assertEqual(data, {"hooks": {"Stop": [{"hooks": [hook]}]}})

    def test_invalid_name_or_mode_is_never_launched(self):
        with self.assertRaises(ValueError):
            self.start(name="--dangerously-skip-permissions")
        with self.assertRaises(ValueError):
            self.start(mode="bypassPermissions")
        self.assertEqual(self.popen.calls, [])
        self.assertFalse(self.logs.exists())

    def test_no_second_launch_while_a_run_is_going(self):
        self.assertFalse(self.launcher.is_running("_s", "p18"))
        self.start()
        self.assertTrue(self.launcher.is_running("_s", "p18"))
        self.assertFalse(self.start())
        self.assertEqual(len(self.popen.calls), 1)

        self.popen.processes[0].exit()
        self.assertFalse(self.launcher.is_running("_s", "p18"))
        self.assertTrue(self.start())
        self.assertEqual(len(self.popen.calls), 2)

    def test_running_matches_relay_folder_or_session_name(self):
        self.start()
        self.assertTrue(self.launcher.is_running("_s", "renamed"))
        self.assertTrue(self.launcher.is_running("_other", "p18"))
        self.assertFalse(self.launcher.is_running("_other", "p19"))

    def test_each_launch_adds_one_line_with_the_log_file(self):
        self.start()
        self.start("_t", "p19", "work2")
        lines = self.log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertRegex(lines[0], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\tp18\twork dir"
                                   r"\tp18_\d{4}-\d\d-\d\d_\d{6}\.txt$")
        self.assertIn("\tp19\twork2\tp19_", lines[1])

    def test_failed_start_is_raised_and_leaves_no_trace(self):
        self.popen.error = OSError("no")
        with self.assertRaises(OSError):
            self.start()
        self.assertFalse(self.launcher.is_running("_s", "p18"))
        self.assertIsNone(self.launcher.run_for("_s"))
        self.assertFalse(self.log.exists())
        self.assertEqual(list(self.logs.iterdir()), [])

    def test_launch_log_failure_still_counts_as_running(self):
        self.launcher = rl.Launcher(self.root, self.logs, popen=self.popen)  # a folder
        with self.assertRaises(rl.LogError):
            self.start()
        self.assertTrue(self.launcher.is_running("_s", "p18"))


class RunTests(LauncherTest):
    """What a run shows, and stopping it."""

    AT = time.mktime((2026, 1, 31, 14, 32, 5, 0, 0, -1))

    def setUp(self):
        super().setUp()
        self.clock = mock.patch.object(rl.time, "time", return_value=self.AT).start()
        self.addCleanup(mock.patch.stopall)

    def run_text(self, folder="_s"):
        return self.launcher.run_for(folder).text()

    def test_no_run_yet(self):
        self.assertIsNone(self.launcher.run_for("_s"))

    def test_running_shows_whole_minutes(self):
        self.start()
        self.assertEqual(self.run_text(), "Running 0m")
        self.clock.return_value += 12 * 60 + 59
        self.assertEqual(self.run_text(), "Running 12m")

    def test_done_keeps_its_time(self):
        self.start()
        self.popen.processes[0].exit(0)
        self.assertEqual(self.run_text(), "Complete 14:32")
        self.clock.return_value += 3600
        self.assertEqual(self.run_text(), "Complete 14:32")

    def test_failed(self):
        self.start()
        self.popen.processes[0].exit(3)
        self.assertEqual(self.run_text(), "Failed 14:32")
        self.assertEqual(self.launcher.run_for("_s").state, "Failed")

    def test_expired_only_if_the_window_says_the_session_is_gone(self):
        for code, expired in ((None, False), (0, False), (1, False), (rl.WINDOW_CLOSED, False),
                              (rl.SESSION_GONE, True)):
            with self.subTest(code=code):
                self.start()
                self.popen.processes[-1].exit(code)
                self.assertEqual(self.launcher.run_for("_s").expired, expired)
                self.popen.processes[-1].exit(0)
        self.start()
        self.popen.processes[-1].exit(rl.SESSION_GONE)
        self.assertEqual(self.run_text(), "Failed 14:32")

    def test_window_script_uses_the_same_code_for_an_expired_session(self):
        script = (Path(rl.__file__).parent / "session_window.ps1").read_text("utf-8")
        self.assertIn(f"$SessionGone = {rl.SESSION_GONE} ", script)
        self.assertIn("This session no longer exists", script)

    def test_window_closed_by_hand_counts_as_stopped(self):
        self.start()
        self.popen.processes[0].exit(rl.WINDOW_CLOSED)
        self.assertEqual(self.run_text(), "Stopped 14:32")

    def test_next_start_replaces_the_finished_state(self):
        self.start()
        self.popen.processes[0].exit(3)
        self.start()
        self.assertEqual(self.run_text(), "Running 0m")

    def close_files(self):
        return [p.name for p in self.logs.glob("*.close")]

    def test_stop_closes_only_that_rows_window(self):
        self.start("_s", "p18")
        self.start("_t", "p19")
        self.assertTrue(self.launcher.run_for("_s").stop())
        self.assertEqual(self.close_files(), ["p18_2026-01-31_143205.close"])
        self.assertEqual((self.logs / self.close_files()[0]).read_text(), "stop")
        self.assertEqual(self.run_text("_s"), "Running 0m")  # until the window is gone
        self.popen.processes[0].exit(0)
        self.assertEqual(self.run_text("_s"), "Stopped 14:32")
        self.assertEqual(self.run_text("_t"), "Running 0m")

    def test_stop_after_it_finished_changes_nothing(self):
        self.start()
        self.popen.processes[0].exit(0)
        self.assertFalse(self.launcher.run_for("_s").stop())
        self.assertEqual(self.close_files(), [])
        self.assertEqual(self.run_text(), "Complete 14:32")


class JobStateTests(LauncherTest):
    """The run column: the latest run together with a waiting message."""

    def setUp(self):
        super().setUp()
        at = time.mktime((2026, 1, 31, 14, 32, 5, 0, 0, -1))
        patcher = mock.patch.object(rl.time, "time", return_value=at)
        patcher.start()
        self.addCleanup(patcher.stop)

    def state(self, waiting):
        return rl.job_state(self.launcher.run_for("_s"), waiting)

    def run_job(self, number, exit_code=None, stop=False):
        self.launcher.start("_s", "p18", "work dir", "auto", job=number)
        if stop:
            self.launcher.run_for("_s").stop()
        if exit_code is not None:
            self.popen.processes[-1].exit(exit_code)

    def test_blank_and_suspended_without_a_run(self):
        self.assertEqual(self.state(None), ("", ""))
        self.assertEqual(self.state("0001"), ("Suspended", "Suspended"))

    def test_running_even_if_a_message_is_waiting(self):
        self.run_job("0001")
        for waiting in (None, "0001", "0002"):
            self.assertEqual(self.state(waiting), ("Running", "Running 0m"))

    def test_complete_until_the_next_job(self):
        self.run_job("0001", 0)
        self.assertEqual(self.state(None), ("Complete", "Complete 14:32"))
        self.assertEqual(self.state("0002"), ("Suspended", "Suspended"))

    def test_failed_and_stopped_stay_visible_for_the_same_job(self):
        self.run_job("0001", 1)
        self.assertEqual(self.state("0001"), ("Failed", "Failed 14:32"))
        self.assertEqual(self.state("0002"), ("Suspended", "Suspended"))
        self.run_job("0001", 0, stop=True)
        self.assertEqual(self.state("0001"), ("Stopped", "Stopped 14:32"))


class ArchitectTests(LauncherTest):
    ID = "6f1c2d3e-4a5b-4c6d-8e7f-0123456789ab"

    def command(self, **changes):
        values = {"session_id": self.ID, "name": "demo-architect", "mode": "plan",
                  "prompt_file": "", "started": False, **changes}
        return rl.architect_command(**values)

    def prompt_file(self):
        path = self.root / "my prompt.md"
        path.write_text("x", encoding="utf-8")
        return str(path)

    def test_first_launch(self):
        first = ["claude", "--session-id", self.ID, "-n", "demo-architect",
                 "--permission-mode", "plan"]
        self.assertEqual(self.command(), first)
        prompt = self.prompt_file()
        self.assertEqual(self.command(prompt_file=prompt),
                         first + ["--append-system-prompt-file", prompt])

    def test_later_launches(self):
        resume = ["claude", "--resume", self.ID, "--permission-mode", "plan"]
        self.assertEqual(self.command(started=True), resume)
        prompt = self.prompt_file()
        self.assertEqual(self.command(started=True, prompt_file=prompt),
                         resume + ["--append-system-prompt-file", prompt])

    def test_never_continues_or_skips_permissions(self):
        for started in (False, True):
            for mode in rl.PERMISSION_MODES:
                text = " ".join(self.command(started=started, mode=mode))
                for flag in ("--continue", " -c ", "dangerously", "bypass"):
                    self.assertNotIn(flag, text)

    def test_invalid_values_are_refused(self):
        for changes in ({"mode": "bypassPermissions"}, {"mode": ""}, {"mode": "Plan"},
                        {"session_id": ""}, {"session_id": "--continue"},
                        {"session_id": self.ID[:-1]}, {"session_id": self.ID + "\n"},
                        {"session_id": "{" + self.ID + "}"}, {"name": ""},
                        {"name": "--continue"}, {"name": 'a" --continue "'}, {"name": "a\\"},
                        {"prompt_file": str(self.root / "gone.md")}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.command(**changes)

    def test_opens_one_window_per_project(self):
        self.assertFalse(self.launcher.architect_running("relay", self.ID))
        command = self.command()
        self.assertTrue(self.launcher.start_architect("relay", self.ID, command, "repo dir"))
        [(args, kwargs)] = self.popen.calls
        self.assertEqual(args, [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
            str(Path(rl.__file__).resolve().parent / "architect_window.ps1")] + command[1:])
        self.assertEqual(kwargs, {"cwd": "repo dir",
                                  "creationflags": subprocess.CREATE_NEW_CONSOLE})
        self.assertTrue(self.launcher.architect_running("relay", "another id"))
        self.assertTrue(self.launcher.architect_running("other relay", self.ID))
        self.assertFalse(self.launcher.architect_running("other relay", "another id"))
        self.assertFalse(self.launcher.start_architect("relay", self.ID, command, "repo dir"))
        self.assertEqual(len(self.popen.calls), 1)
        self.popen.processes[0].exit(0)
        self.assertFalse(self.launcher.architect_running("relay", self.ID))


class NewestLogTests(TempDirTest):
    def test_no_logs(self):
        self.assertIsNone(rl.newest_log(self.root / "logs", "p18"))

    def test_newest_for_that_session_only(self):
        for name in ("p18_2026-01-31_090000.txt", "p18_2026-02-01_080000.txt",
                     "p18_b_2026-03-01_000000.txt", "p1_2026-03-01_000000.txt",
                     "p18_notes.txt"):
            write(self.root / name, "")
        self.assertEqual(rl.newest_log(self.root, "p18"),
                         self.root / "p18_2026-02-01_080000.txt")
        self.assertEqual(rl.newest_log(self.root, "p18_b"),
                         self.root / "p18_b_2026-03-01_000000.txt")


if __name__ == "__main__":
    unittest.main()
