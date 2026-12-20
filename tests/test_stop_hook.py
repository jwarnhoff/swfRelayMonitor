"""Tests for the end-of-turn hook. They use temporary folders only."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stop_hook  # noqa: E402


class StopHookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "run.txt"
        self.close = Path(tmp.name) / "run.close"

    def turn_ends(self, message, **kwargs):
        """Run the hook for one turn. Returns what it prints for Claude Code."""
        fields = {"last_assistant_message": message,
                  "stop_hook_active": kwargs.pop("active", False)}
        data = json.dumps(fields, ensure_ascii=False)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            stop_hook.run(io.BytesIO(data.encode("utf-8")), self.log, self.close, **kwargs)
        return output.getvalue()

    def test_finished_session_closes_its_window(self):
        for ending in ("RELAY RUN COMPLETE", "**RELAY RUN COMPLETE**", "`RELAY RUN COMPLETE`.\n"):
            with self.subTest(ending=ending):
                self.close.unlink(missing_ok=True)
                self.turn_ends(f"All done.\n\n{ending}")
                self.assertTrue(self.close.exists())

    def test_question_leaves_the_window_open(self):
        for message in ("Which one do you want?", "",
                        "I'll write RELAY RUN COMPLETE when I'm done. May I go on?",
                        "RELAY RUN COMPLETE\n\nOne more question: A or B?"):
            with self.subTest(message=message):
                self.turn_ends(message)
                self.assertFalse(self.close.exists())

    def test_every_message_is_added_to_the_log(self):
        self.turn_ends("First: é")
        self.turn_ends("Second")
        text = self.log.read_text(encoding="utf-8")
        self.assertLess(text.index("First: é"), text.index("Second"))


class AutoAnswerTests(StopHookTests):
    """The same tests again with auto-answer on, and the nudges."""

    QUESTION = "Both work.\n\nShall I take A or B?"

    def turn_ends(self, message, auto_answer=True, **kwargs):
        return super().turn_ends(message, auto_answer=auto_answer, **kwargs)

    def counter(self):
        return self.close.with_suffix(".nudges")

    def test_question_gets_a_nudge_in_the_documented_format(self):
        self.assertEqual(json.loads(self.turn_ends(self.QUESTION)), {
            "decision": "block",
            "reason": "Nobody is available to answer. Choose the option you would recommend, "
                      "add it to Decided without you in your report, and continue. If this is "
                      "one of the gates in your project rules, write your report to the "
                      "architect instead and end with the finished line."})
        self.assertFalse(self.close.exists())

    def test_at_most_two_nudges_each_in_the_log(self):
        self.assertTrue(self.turn_ends(self.QUESTION))
        self.assertTrue(self.turn_ends(self.QUESTION, active=True))
        self.assertEqual(self.turn_ends(self.QUESTION, active=True), "")
        self.assertEqual(self.turn_ends(self.QUESTION), "")  # per run, not per turn
        lines = self.log.read_text(encoding="utf-8").splitlines()
        self.assertEqual([line for line in lines if "nudge" in line],
                         ["auto-answer nudge 1 of 2", "auto-answer nudge 2 of 2"])
        self.assertFalse(self.close.exists())

    def test_no_nudge_when_finished(self):
        output = self.turn_ends("Shall I go on?\n\nIs this all?\nRELAY RUN COMPLETE")
        self.assertEqual(output, "")
        self.assertTrue(self.close.exists())
        self.assertFalse(self.counter().exists())

    def test_no_nudge_without_a_question_in_the_last_paragraph(self):
        for message in ("", "Waiting for the tests.", "Why? Because.\n\nStill running.\n \n"):
            with self.subTest(message=message):
                self.assertEqual(self.turn_ends(message), "")
        self.assertFalse(self.counter().exists())

    def test_no_nudge_with_auto_answer_off(self):
        self.assertEqual(self.turn_ends(self.QUESTION, auto_answer=False), "")
        self.assertFalse(self.counter().exists())
        self.assertNotIn("nudge", self.log.read_text(encoding="utf-8"))

    def test_no_nudge_if_the_count_cannot_be_trusted(self):
        # Already kept working by a stop hook, but there's no count of ours.
        self.assertEqual(self.turn_ends(self.QUESTION, active=True), "")
        self.counter().write_text("?", encoding="utf-8")
        self.assertEqual(self.turn_ends(self.QUESTION), "")
        self.counter().unlink()
        with mock.patch.object(Path, "write_text", side_effect=OSError("full")):
            self.assertEqual(self.turn_ends(self.QUESTION), "")

    def test_window_removes_the_counter_with_the_close_file(self):
        self.turn_ends(self.QUESTION)
        self.assertEqual(self.counter().name, "run.nudges")
        script = (Path(stop_hook.__file__).parent / "session_window.ps1").read_text("utf-8")
        self.assertIn("$Nudges = [IO.Path]::ChangeExtension($Close, '.nudges')", script)
        cleanup = script[script.index("} finally {"):]
        self.assertIn("Remove-Item -LiteralPath $Settings, $Close, $Nudges", cleanup)


class InboxTests(StopHookTests):
    """The same tests again with an inbox, and the nudges for messages that arrive in it."""

    DONE = "All done.\n\nRELAY RUN COMPLETE"
    QUESTION = "Shall I take A or B?"

    def setUp(self):
        super().setUp()
        self.inbox = self.close.parent / "_relay" / "_s" / "to_builder"
        self.inbox.mkdir(parents=True)

    def turn_ends(self, message, **kwargs):
        return super().turn_ends(message, **{"inbox": self.inbox, **kwargs})

    def message(self, name, status="new"):
        (self.inbox / name).write_text(f"from: architect\nstatus: {status}\n\nstatus: new\n",
                                       encoding="utf-8")

    def nudged(self):
        return self.close.with_suffix(".inbox")

    def log_lines(self, text):
        return [line for line in self.log.read_text(encoding="utf-8").splitlines()
                if text in line]

    def reason(self, names):
        return (f"A new message arrived in your inbox while you were working: {names}. Read it "
                "and act on it, marking it read and done as your project rules say, then finish "
                "as usual with the finished line.")

    def assert_nudge(self, output, names):
        self.assertEqual(json.loads(output), {"decision": "block", "reason": self.reason(names)})
        self.assertFalse(self.close.exists())

    def assert_closes(self, output):
        self.assertEqual(output, "")
        self.assertEqual(self.close.read_text(encoding="utf-8"), "finished")

    def test_a_new_message_keeps_a_finished_session_working(self):
        self.message("0001_a.md", "done")
        self.message("0002_b.md")
        self.assert_nudge(self.turn_ends(self.DONE), "0002_b.md")
        self.assertEqual(self.log_lines("nudge"), ["inbox nudge 1 of 3: 0002_b.md"])

    def test_one_nudge_names_all_the_new_messages(self):
        self.message("0002_b.md")
        self.message("0001_a.md")
        self.assert_nudge(self.turn_ends(self.DONE), "0001_a.md, 0002_b.md")
        self.assertEqual(self.log_lines("nudge"), ["inbox nudge 1 of 3: 0001_a.md, 0002_b.md"])

    def test_a_message_gets_only_one_nudge(self):
        self.message("0001_a.md")
        self.turn_ends(self.DONE)
        self.assert_closes(self.turn_ends(self.DONE, active=True))
        self.assertEqual(len(self.log_lines("nudge")), 1)

    def test_messages_that_arrive_at_different_times_get_one_nudge_each(self):
        self.message("0001_a.md")
        self.assert_nudge(self.turn_ends(self.DONE), "0001_a.md")
        self.message("0002_b.md")  # the first one is still new
        self.assert_nudge(self.turn_ends(self.DONE, active=True), "0002_b.md")
        self.assert_closes(self.turn_ends(self.DONE, active=True))

    def test_at_most_three_nudges(self):
        for number in (1, 2, 3):
            self.message(f"000{number}_a.md")
            self.assert_nudge(self.turn_ends(self.DONE), f"000{number}_a.md")
        self.message("0004_a.md")
        self.assert_closes(self.turn_ends(self.DONE))
        self.assertEqual(len(self.log_lines("nudge")), 3)

    def test_only_new_markdown_files_count(self):
        for status in ("read", "done", "banana"):
            self.message(f"0001_{status}.md", status)
        self.message("0002_note.txt")
        (self.inbox / "0003_folder.md").mkdir()
        (self.inbox / "0004_no_header.md").write_text("\nstatus: new\n", encoding="utf-8")
        self.assert_closes(self.turn_ends(self.DONE))
        self.assertFalse(self.nudged().exists())

    def test_every_markdown_file_is_checked_whatever_its_name(self):
        self.message("note.MD")
        self.assert_nudge(self.turn_ends(self.DONE), "note.MD")

    def test_no_check_without_the_finished_line(self):
        self.message("0001_a.md")
        for message in ("Still working.", self.QUESTION, ""):
            with self.subTest(message=message):
                self.assertEqual(self.turn_ends(message), "")
        self.assertFalse(self.close.exists())
        self.assertFalse(self.nudged().exists())

    def test_a_missing_inbox_closes_and_says_why(self):
        self.assert_closes(self.turn_ends(self.DONE, inbox=self.inbox / "gone"))
        [line] = self.log_lines("inbox")
        self.assertTrue(line.startswith("inbox not checked: "))
        self.assertIn("gone", line)

    def test_a_message_that_cannot_be_opened_closes_and_says_why(self):
        self.message("0001_a.md")
        self.message("0002_b.md")

        def locked(path, *args, **kwargs):
            if Path(path).name == "0002_b.md":
                raise PermissionError(13, "Permission denied", str(path))
            return open(path, *args, **kwargs)
        with mock.patch.object(stop_hook, "open", locked, create=True):
            self.assert_closes(self.turn_ends(self.DONE))
        [line] = self.log_lines("inbox not checked: ")
        self.assertIn("0002_b.md", line)

    def test_no_nudge_if_the_names_cannot_be_trusted(self):
        # Without them the same message could keep the session going for ever.
        self.message("0001_a.md")
        self.nudged().write_text("?", encoding="utf-8")
        self.assert_closes(self.turn_ends(self.DONE))
        self.assertEqual(len(self.log_lines("inbox not checked: ")), 1)
        self.nudged().unlink()
        self.nudged().mkdir()  # can't be read or saved
        self.close.unlink()
        self.assert_closes(self.turn_ends(self.DONE))

    def test_without_an_inbox_nothing_is_checked(self):
        self.message("0001_a.md")
        self.assert_closes(self.turn_ends(self.DONE, inbox=None))
        self.assertFalse(self.nudged().exists())
        self.assertEqual(self.log_lines("inbox"), [])

    def test_the_two_kinds_of_nudge_are_counted_separately(self):
        def question():
            return self.turn_ends(self.QUESTION, auto_answer=True, active=True)

        def done():
            return self.turn_ends(self.DONE, auto_answer=True, active=True)
        for number in (1, 2, 3):
            self.message(f"000{number}_a.md")
            self.assertIn("A new message arrived", done())
            # Also the first time: it was our own inbox nudge that kept the session working.
            self.assertEqual("Nobody is available" in question(), number <= 2)
        self.message("0004_a.md")
        self.assert_closes(done())
        self.assertEqual(self.log_lines("nudge"), [
            "inbox nudge 1 of 3: 0001_a.md", "auto-answer nudge 1 of 2",
            "inbox nudge 2 of 3: 0002_a.md", "auto-answer nudge 2 of 2",
            "inbox nudge 3 of 3: 0003_a.md"])

    def test_the_relay_is_never_changed(self):
        def relay():
            root = self.inbox.parent.parent
            return {path.relative_to(root): path.read_bytes() if path.is_file() else None
                    for path in root.rglob("*")}
        self.message("0001_a.md")
        self.message("0002_b.md", "read")
        (self.inbox / "0003_c.md").write_bytes(b"\xef\xbb\xbfstatus: new\r\n\r\n\xff")
        before = relay()
        self.assertTrue(self.turn_ends(self.DONE))
        self.turn_ends(self.QUESTION, auto_answer=True)
        self.assert_closes(self.turn_ends(self.DONE))
        self.assertEqual(relay(), before)

    def test_window_removes_the_names_with_the_close_file(self):
        self.message("0001_a.md")
        self.turn_ends(self.DONE)
        self.assertEqual(self.nudged().name, "run.inbox")
        script = (Path(stop_hook.__file__).parent / "session_window.ps1").read_text("utf-8")
        self.assertIn("$Inbox = [IO.Path]::ChangeExtension($Close, '.inbox')", script)
        cleanup = script[script.index("} finally {"):]
        self.assertIn("$Settings, $Close, $Nudges, $Inbox", cleanup)


class ArgumentTests(unittest.TestCase):
    def test_arguments_with_and_without_the_options(self):
        inbox = str(Path("relay") / "_s" / "to_builder")
        for options, expected in (
                ([], (False, None)),  # the old forms
                (["auto-answer"], (True, None)),
                ([inbox], (False, inbox)),
                (["auto-answer", inbox], (True, inbox))):
            with self.subTest(options=options):
                self.assertEqual(stop_hook.parse_args(["log", "close"] + options),
                                 ("log", "close") + expected)


if __name__ == "__main__":
    unittest.main()
