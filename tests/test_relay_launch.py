"""Tests for the Start button's logic. Nothing is really launched: the process
start is replaced by a test double. They use temporary folders only."""

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relay_core as rc  # noqa: E402
import relay_launch as rl  # noqa: E402


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class FakeProcess:
    """Stands in for a Popen object: running until it exits or is terminated."""

    def __init__(self):
        self.exit_code = None
        self.terminated = False

    def poll(self):
        return self.exit_code

    def exit(self, code=0):
        self.exit_code = code

    def terminate(self):
        self.terminated = True
        self.exit_code = 1

    def wait(self, timeout=None):
        return self.exit_code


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
        self.work.mkdir()

    def session(self, statuses=("new",), name="p18", work=None, state=True):
        for i, status in enumerate(statuses, 1):
            write(self.relay / "_s" / "to_builder" / f"{i:04d}_architect_to_s.md",
                  f"status: {status}\n\nbody\n")
        if state:
            write(self.relay / "_s" / "STATE.md",
                  f"session_name: {name}\nwork_folder: {work or self.work}\n\n")
        [session] = rc.scan_relay(self.relay)
        return session

    def problem(self, session, running=False, mode="acceptEdits"):
        state = rl.read_state(self.relay / "_s" / "STATE.md")
        return rl.start_problem(session, state, running, mode)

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

    def test_run_still_going(self):
        self.assertIn("still going", self.problem(self.session(), running=True))

    def test_permission_modes(self):
        session = self.session()
        for mode in ("default", "acceptEdits", "plan"):
            with self.subTest(mode=mode):
                self.assertIsNone(self.problem(session, mode=mode))
        for mode in ("bypassPermissions", "dontAsk", "auto", "acceptedits", "plan --x"):
            with self.subTest(mode=mode):
                problem = self.problem(session, mode=mode)
                self.assertIn("CLAUDE_PERMISSION_MODE", problem)
                self.assertIn(mode, problem)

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


class LauncherTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.popen = FakePopen()
        self.log = self.root / "launch_log.txt"
        self.logs = self.root / "logs"
        self.launcher = rl.Launcher(self.log, self.logs, popen=self.popen)

    def start(self, folder="_s", name="p18", work="work dir", mode="acceptEdits"):
        return self.launcher.start(folder, name, work, mode)


class LauncherTests(LauncherTest):
    def test_exact_command_folder_and_log_file(self):
        at = time.mktime((2026, 1, 31, 14, 32, 5, 0, 0, -1))
        with mock.patch.object(rl.time, "time", return_value=at):
            self.assertTrue(self.start(mode="plan"))
        [(args, kwargs)] = self.popen.calls
        self.assertEqual(args, ["claude", "-p", "--resume", "p18",
                                "--permission-mode", "plan",
                                "check your relay inbox. Nobody can answer questions during "
                                "this run. If you cannot complete the work, or something "
                                "you need is refused, write to the architect in your "
                                "to_architect folder before you finish: say what stopped "
                                "you, what is done so far and what you need."])
        output = kwargs.pop("stdout")
        self.assertEqual(Path(output.name), self.logs / "p18_2026-01-31_143205.txt")
        self.assertTrue(output.closed)  # the monitor doesn't hold the log open
        self.assertEqual(kwargs, {"cwd": "work dir", "stdin": subprocess.DEVNULL,
                                  "stderr": subprocess.STDOUT,
                                  "creationflags": subprocess.CREATE_NO_WINDOW})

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
        self.assertIsNone(rl.newest_log(self.logs, "p18"))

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
        self.assertEqual(self.run_text(), "running 0m")
        self.clock.return_value += 12 * 60 + 59
        self.assertEqual(self.run_text(), "running 12m")

    def test_done_keeps_its_time(self):
        self.start()
        self.popen.processes[0].exit(0)
        self.assertEqual(self.run_text(), "done 14:32")
        self.clock.return_value += 3600
        self.assertEqual(self.run_text(), "done 14:32")

    def test_failed_shows_the_exit_code(self):
        self.start()
        self.popen.processes[0].exit(3)
        self.assertEqual(self.run_text(), "failed 14:32 (exit 3)")
        self.assertEqual(self.launcher.run_for("_s").state, "failed")

    def test_next_start_replaces_the_finished_state(self):
        self.start()
        self.popen.processes[0].exit(3)
        self.start()
        self.assertEqual(self.run_text(), "running 0m")

    def test_stop_ends_only_that_rows_process(self):
        self.start("_s", "p18")
        self.start("_t", "p19")
        self.assertTrue(self.launcher.run_for("_s").stop())
        self.assertEqual([p.terminated for p in self.popen.processes], [True, False])
        self.assertEqual(self.run_text("_s"), "stopped 14:32")
        self.assertEqual(self.run_text("_t"), "running 0m")

    def test_stop_after_it_finished_changes_nothing(self):
        self.start()
        self.popen.processes[0].exit(0)
        self.assertFalse(self.launcher.run_for("_s").stop())
        self.assertFalse(self.popen.processes[0].terminated)
        self.assertEqual(self.run_text(), "done 14:32")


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
