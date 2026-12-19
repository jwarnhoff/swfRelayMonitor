"""Tests for the Start button's logic. Nothing is really launched: the process
start is replaced by a test double. They use temporary folders only."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relay_core as rc  # noqa: E402
import relay_launch as rl  # noqa: E402


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class FakeProcess:
    """Stands in for a Popen object: running until close() is called."""

    def __init__(self):
        self.exit_code = None

    def poll(self):
        return self.exit_code

    def close(self):
        self.exit_code = 0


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
        state = self.read("updated: today\nsession_name: p18-build\n"
                          "work_folder: C:\\path\\to\\work\nnote: x\n\nbody\n")
        self.assertEqual(state, {"session_name": "p18-build",
                                 "work_folder": "C:\\path\\to\\work"})

    def test_missing_file(self):
        self.assertIsNone(rl.read_state(self.root / "STATE.md"))

    def test_missing_or_empty_fields(self):
        self.assertEqual(self.read("session_name: a\n\nbody\n"),
                         {"session_name": "a", "work_folder": ""})
        self.assertEqual(self.read("work_folder: C:\\w\nsession_name:\n\n"),
                         {"session_name": "", "work_folder": "C:\\w"})

    def test_body_is_not_read(self):
        self.assertEqual(self.read("note: x\n\nsession_name: a\nwork_folder: C:\\w\n"),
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

    def problem(self, session, running=False):
        state = rl.read_state(self.relay / "_s" / "STATE.md")
        return rl.start_problem(session, state, running)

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

    def test_terminal_still_running(self):
        self.assertIn("still open", self.problem(self.session(), running=True))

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


class LauncherTests(TempDirTest):
    def setUp(self):
        super().setUp()
        self.popen = FakePopen()
        self.log = self.root / "launch_log.txt"
        self.launcher = rl.Launcher(self.log, popen=self.popen)

    def test_exact_command_and_folder(self):
        self.assertTrue(self.launcher.start("_s", "p18", "C:\\path\\to\\work"))
        [(args, kwargs)] = self.popen.calls
        self.assertEqual(args, ["cmd", "/k", "claude", "--resume", "p18",
                                "check your relay inbox"])
        self.assertEqual(kwargs, {"cwd": "C:\\path\\to\\work",
                                  "creationflags": subprocess.CREATE_NEW_CONSOLE})
        self.assertEqual(subprocess.list2cmdline(args),
                         'cmd /k claude --resume p18 "check your relay inbox"')

    def test_invalid_name_is_never_launched(self):
        with self.assertRaises(ValueError):
            self.launcher.start("_s", "--dangerously-skip-permissions", "C:\\w")
        self.assertEqual(self.popen.calls, [])

    def test_no_second_launch_while_the_first_is_running(self):
        self.assertFalse(self.launcher.is_running("_s", "p18"))
        self.launcher.start("_s", "p18", "C:\\w")
        self.assertTrue(self.launcher.is_running("_s", "p18"))
        self.assertFalse(self.launcher.start("_s", "p18", "C:\\w"))
        self.assertEqual(len(self.popen.calls), 1)

        self.popen.processes[0].close()
        self.assertFalse(self.launcher.is_running("_s", "p18"))
        self.assertTrue(self.launcher.start("_s", "p18", "C:\\w"))
        self.assertEqual(len(self.popen.calls), 2)

    def test_running_matches_relay_folder_or_session_name(self):
        self.launcher.start("_s", "p18", "C:\\w")
        self.assertTrue(self.launcher.is_running("_s", "renamed"))
        self.assertTrue(self.launcher.is_running("_other", "p18"))
        self.assertFalse(self.launcher.is_running("_other", "p19"))

    def test_each_launch_adds_one_log_line(self):
        self.launcher.start("_s", "p18", "C:\\w")
        self.launcher.start("_t", "p19", "C:\\v")
        lines = self.log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertRegex(lines[0], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\tp18\tC:\\w$")
        self.assertTrue(lines[1].endswith("\tp19\tC:\\v"))

    def test_failed_start_is_raised_and_not_logged(self):
        launcher = rl.Launcher(self.log, popen=FakePopen(OSError("no")))
        with self.assertRaises(OSError):
            launcher.start("_s", "p18", "C:\\w")
        self.assertFalse(launcher.is_running("_s", "p18"))
        self.assertFalse(self.log.exists())

    def test_log_failure_still_counts_as_running(self):
        launcher = rl.Launcher(self.root, popen=self.popen)  # a folder: can't be written
        with self.assertRaises(rl.LogError):
            launcher.start("_s", "p18", "C:\\w")
        self.assertTrue(launcher.is_running("_s", "p18"))


if __name__ == "__main__":
    unittest.main()
