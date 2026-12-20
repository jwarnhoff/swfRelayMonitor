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


if __name__ == "__main__":
    unittest.main()
