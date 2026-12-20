"""Tests for reading .env. They use temporary folders only."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relay_env  # noqa: E402


class EnvTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.env = self.root / ".env"

    def write(self, text, encoding="utf-8"):
        self.env.write_text(text, encoding=encoding)


class ParserTests(EnvTest):
    def parsed(self, text):
        self.write(text)
        return relay_env.read_env(self.env)

    def test_key_and_value(self):
        self.assertEqual(self.parsed("RELAY_DIR=some/relay\n"), {"RELAY_DIR": "some/relay"})

    def test_comments_and_blank_lines_are_ignored(self):
        self.assertEqual(
            self.parsed("# a comment\n\n   \n  # RELAY_DIR=old\nRELAY_DIR=relay\n\n"),
            {"RELAY_DIR": "relay"})

    def test_quotes_around_the_value_are_removed(self):
        for text in ('RELAY_DIR="my relay"', "RELAY_DIR='my relay'"):
            with self.subTest(text=text):
                self.assertEqual(self.parsed(text), {"RELAY_DIR": "my relay"})

    def test_unmatched_quotes_are_kept(self):
        for value in ('"relay', "relay'", "\"relay'", '"'):
            with self.subTest(value=value):
                self.assertEqual(self.parsed(f"RELAY_DIR={value}"), {"RELAY_DIR": value})

    def test_surrounding_spaces_are_trimmed(self):
        self.assertEqual(self.parsed("  RELAY_DIR  =   my relay  \n"), {"RELAY_DIR": "my relay"})

    def test_unknown_keys_and_other_lines_are_ignored(self):
        self.assertEqual(self.parsed("OTHER=1\nnot a setting\nRELAY_DIR=relay\n"),
                         {"RELAY_DIR": "relay"})

    def test_value_is_taken_literally(self):
        # Backslashes aren't escapes, and = and # can be part of a folder name.
        self.assertEqual(self.parsed("RELAY_DIR=new\\table=1 #2\n"),
                         {"RELAY_DIR": "new\\table=1 #2"})

    def test_byte_order_mark(self):
        self.write("RELAY_DIR=relay\n", encoding="utf-8-sig")
        self.assertEqual(relay_env.read_env(self.env), {"RELAY_DIR": "relay"})

    def test_missing_or_unreadable_file_is_empty(self):
        self.assertEqual(relay_env.read_env(self.env), {})
        self.env.write_bytes(b"\xff\xfeR\x00")
        self.assertEqual(relay_env.read_env(self.env), {})


class RelayDirTests(EnvTest):
    def relay_dir(self, **environ):
        return relay_env.relay_dir(self.env, environ)

    def test_absolute_path_is_kept(self):
        folder = str(self.root / "elsewhere")
        self.write(f"RELAY_DIR={folder}\n")
        self.assertEqual(self.relay_dir(), folder)

    def test_relative_path_is_resolved_against_the_repository_root(self):
        other = self.root / "other"
        other.mkdir()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(other)
        self.write("RELAY_DIR=data/relay\n")
        self.assertEqual(self.relay_dir(), str(self.root / "data" / "relay"))
        self.write("RELAY_DIR=../relay\n")
        self.assertEqual(self.relay_dir(), str(self.root.parent / "relay"))

    def test_environment_variable_overrides_env_file(self):
        self.write("RELAY_DIR=from_file\n")
        self.assertEqual(self.relay_dir(RELAY_DIR="from_environment"),
                         str(self.root / "from_environment"))

    def test_environment_variable_works_without_env_file(self):
        self.assertEqual(self.relay_dir(RELAY_DIR="relay"), str(self.root / "relay"))

    def test_missing_or_empty_is_empty(self):
        self.assertEqual(self.relay_dir(), "")  # no .env
        for text in ("", "OTHER=1\n", "RELAY_DIR=\n", 'RELAY_DIR=""\n', 'RELAY_DIR=" "\n'):
            with self.subTest(text=text):
                self.write(text)
                self.assertEqual(self.relay_dir(), "")


class PermissionModeTests(EnvTest):
    def mode(self, **environ):
        return relay_env.permission_mode(self.env, environ)

    def test_default_when_missing_or_empty(self):
        self.assertEqual(self.mode(), "acceptEdits")  # no .env
        self.write("RELAY_DIR=relay\nCLAUDE_PERMISSION_MODE=\n")
        self.assertEqual(self.mode(), "acceptEdits")

    def test_value_is_returned_as_written(self):
        # Whether it's allowed is checked where it's used, so the window can say why not.
        for value in ("default", "plan", "bypassPermissions"):
            with self.subTest(value=value):
                self.write(f"CLAUDE_PERMISSION_MODE={value}\n")
                self.assertEqual(self.mode(), value)

    def test_environment_variable_overrides_env_file(self):
        self.write("CLAUDE_PERMISSION_MODE=default\n")
        self.assertEqual(self.mode(CLAUDE_PERMISSION_MODE="plan"), "plan")


class AutoAnswerTests(EnvTest):
    def value(self, **environ):
        return relay_env.auto_answer(self.env, environ)

    def test_on_when_missing_or_empty(self):
        self.assertEqual(self.value(), "on")  # no .env
        self.write("RELAY_DIR=relay\nAUTO_ANSWER=\n")
        self.assertEqual(self.value(), "on")

    def test_on_off_and_anything_else_as_written(self):
        # Like the permission mode, it's checked where it's used.
        for text, value in (("on", "on"), ("off", "off"), ("Off", "off"), ("no", "no")):
            with self.subTest(text=text):
                self.write(f"AUTO_ANSWER={text}\n")
                self.assertEqual(self.value(), value)

    def test_environment_variable_overrides_env_file(self):
        self.write("AUTO_ANSWER=on\n")
        self.assertEqual(self.value(AUTO_ANSWER="off"), "off")


if __name__ == "__main__":
    unittest.main()
