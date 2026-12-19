"""Tests for the end-of-turn hook. They use temporary folders only."""

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stop_hook  # noqa: E402


class StopHookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "run.txt"
        self.close = Path(tmp.name) / "run.close"

    def turn_ends(self, message):
        data = json.dumps({"last_assistant_message": message}, ensure_ascii=False)
        stop_hook.run(io.BytesIO(data.encode("utf-8")), self.log, self.close)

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


if __name__ == "__main__":
    unittest.main()
