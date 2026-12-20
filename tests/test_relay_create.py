"""Tests for the three actions that create things. Temporary folders only."""

import os
import re
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relay_core as rc  # noqa: E402
import relay_create as create  # noqa: E402
import relay_launch as rl  # noqa: E402
import relay_projects as rp  # noqa: E402

RULE_FILES = ["ARCHITECT.md", "ARCHITECT_STATE.md", "ROUTING.md"]


def snapshot(folder):
    """Every path under a folder, with the contents of files."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() if p.is_file() else None
            for p in Path(folder).rglob("*")}


class CreateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()


class TemplateTests(unittest.TestCase):
    def test_only_the_two_placeholders_are_used(self):
        self.assertEqual(sorted(p.name for p in create.TEMPLATES_DIR.iterdir()), RULE_FILES)
        for name in RULE_FILES:
            with self.subTest(name=name):
                text = (create.TEMPLATES_DIR / name).read_text(encoding="utf-8")
                self.assertLessEqual(set(re.findall(r"\{\{.*?\}\}", text)),
                                     {"{{PROJECT_NAME}}", "{{RELAY_PATH}}"})
                self.assertIn("{{PROJECT_NAME}}", text)

    def test_stop_reports_have_a_decided_without_you_section(self):
        text = (create.TEMPLATES_DIR / "ROUTING.md").read_text(encoding="utf-8")
        messages = text[text.index("## Message files"):text.index("## STATE.md")]
        self.assertIn("**Decided without you:**", messages)
        self.assertIn("reverse", messages)

    def test_filling_does_not_fill_the_filled_in_text(self):
        self.assertEqual(create.fill("{{PROJECT_NAME}} {{RELAY_PATH}}", "{{RELAY_PATH}}", "r"),
                         "{{RELAY_PATH}} r")


class CreateRelayTests(CreateTest):
    def test_creates_the_three_filled_files_and_nothing_else(self):
        relay = create.create_relay(self.root, "Demo & co")
        self.assertEqual(relay, self.root / "_relay")
        self.assertEqual(sorted(snapshot(self.root)),
                         ["_relay"] + [f"_relay/{name}" for name in RULE_FILES])
        for name in RULE_FILES:
            with self.subTest(name=name):
                text = (relay / name).read_text(encoding="utf-8")
                self.assertIn("Demo & co", text)
                self.assertNotIn("{{", text)
                self.assertNotIn("}}", text)
        self.assertIn(str(relay), (relay / "ARCHITECT.md").read_text(encoding="utf-8"))

    def test_refuses_an_existing_relay_and_leaves_it_untouched(self):
        (self.root / "_relay").mkdir()
        (self.root / "_relay" / "mine.txt").write_text("x", encoding="utf-8")
        before = snapshot(self.root)
        with self.assertRaises(FileExistsError):
            create.create_relay(self.root, "Demo")
        self.assertEqual(snapshot(self.root), before)

    def test_is_complete_before_it_gets_its_name(self):
        seen = []
        rename = os.rename

        def watch(source, target):
            seen.append((sorted(p.name for p in Path(source).iterdir()),
                         Path(source).parent, Path(target).exists()))
            rename(source, target)
        with mock.patch.object(create.os, "rename", watch):
            create.create_relay(self.root, "Demo")
        self.assertEqual(seen, [(RULE_FILES, self.root, False)])

    def test_failure_leaves_nothing_behind(self):
        (self.root / "mine.txt").write_text("x", encoding="utf-8")
        before = snapshot(self.root)
        for target in ("rename", "write"):
            patch = (mock.patch.object(create.os, "rename", side_effect=OSError("no"))
                     if target == "rename" else
                     mock.patch.object(create, "_write", side_effect=[None, OSError("full")]))
            with self.subTest(target=target), patch, self.assertRaises(OSError):
                create.create_relay(self.root, "Demo")
            self.assertEqual(snapshot(self.root), before)

    def test_start_line(self):
        self.assertEqual(create.architect_start_line(self.root / "_relay"),
                         f"Read {self.root / '_relay' / 'ARCHITECT.md'} and follow its "
                         '"First time" steps.')


class GitignoreTests(CreateTest):
    def setUp(self):
        super().setUp()
        self.file = self.root / ".gitignore"

    def add(self, before):
        if before is not None:
            self.file.write_bytes(before)
        create.add_gitignore_line(self.root)
        return self.file.read_bytes()

    def test_creates_the_file_if_there_is_none(self):
        self.assertEqual(self.add(None), b"_relay/*/\n")

    def test_appends_and_keeps_other_lines_and_line_endings(self):
        for before, after in ((b"a\n\n# b\n", b"a\n\n# b\n_relay/*/\n"),
                              (b"a\r\nb\r\n", b"a\r\nb\r\n_relay/*/\r\n"),
                              (b"a\nno newline \xe9", b"a\nno newline \xe9\n_relay/*/\n"),
                              (b"_relay/\n#_relay/*/\n", b"_relay/\n#_relay/*/\n_relay/*/\n")):
            with self.subTest(before=before):
                self.assertEqual(self.add(before), after)

    def test_is_never_added_twice(self):
        for before in (b"_relay/*/\n", b"a\r\n_relay/*/\r\nb\r\n", b"_relay/*/"):
            with self.subTest(before=before):
                self.assertEqual(self.add(before), before)
        self.add(b"a\n")
        create.add_gitignore_line(self.root)
        self.assertEqual(self.file.read_bytes().count(b"_relay/*/"), 1)

    def test_utf16_file_is_refused(self):
        before = "a\n".encode("utf-16")
        with self.assertRaises(OSError):
            self.add(before)
        self.assertEqual(self.file.read_bytes(), before)

    def test_state(self):
        self.assertEqual(create.gitignore_state(self.root), "not git")
        (self.root / ".git").write_text("gitdir: elsewhere", encoding="utf-8")  # a worktree
        self.assertEqual(create.gitignore_state(self.root), "missing")
        self.file.write_bytes(b"x\n_relay/*/\n")
        self.assertEqual(create.gitignore_state(self.root), "present")


class NewSessionTests(CreateTest):
    def setUp(self):
        super().setUp()
        self.relay = self.root / "_relay"
        self.relay.mkdir()
        self.work = self.root / "work"
        (self.work / ".git").mkdir(parents=True)
        self.projects = [rp.Project("Demo", str(self.relay))]
        self.started = rl.StartedSessions(self.root / "sessions_started.json")

    def create(self, folder="_docs_session", name="docs-1", work=None):
        return create.create_session(self.relay, folder, name, str(work or self.work),
                                     self.projects, self.started)

    def session_name(self):
        return rl.read_state(self.relay / "_docs_session" / "STATE.md")["session_name"]

    def problem(self, folder="_docs_session", name="docs-1", work=None):
        return create.session_problem(self.relay, folder, name,
                                      str(self.work) if work is None else work,
                                      self.projects)

    def test_creates_the_folders_and_state_file(self):
        self.create()
        self.assertEqual(sorted(snapshot(self.relay)),
                         ["_docs_session", "_docs_session/STATE.md",
                          "_docs_session/to_architect", "_docs_session/to_builder"])
        state = self.relay / "_docs_session" / "STATE.md"
        self.assertEqual(state.read_text(encoding="utf-8"),
                         f"session_name: docs-1\nwork_folder: {self.work}\n\n"
                         "Created by the Relay Monitor's New session button. The builder "
                         "rewrites this file at each stop report; it keeps these two header "
                         "lines.\n")

    def test_without_an_id_it_makes_one_that_is_not_started_yet(self):
        self.create(name="")
        session_id = self.session_name()
        self.assertEqual(str(uuid.UUID(session_id, version=4)), session_id)
        self.assertFalse(self.started.is_started(session_id))
        state = (self.relay / "_docs_session" / "STATE.md").read_text(encoding="utf-8")
        self.assertTrue(state.startswith(
            f"session_name: {session_id}\nwork_folder: {self.work}\n\n"))

    def test_an_id_that_is_filled_in_is_kept_and_counts_as_started(self):
        session_id = "6f1c2d3e-4a5b-4c6d-8e7f-0123456789ab"
        self.create(name=session_id)
        self.assertEqual(self.session_name(), session_id)
        self.assertTrue(self.started.is_started(session_id))

    def test_nothing_is_created_if_the_new_id_cannot_be_saved(self):
        with mock.patch.object(rl.StartedSessions, "add", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                self.create(name="")
        self.assertEqual(snapshot(self.relay), {})

    def test_the_monitor_finds_it_and_reads_its_state(self):
        self.create()
        self.assertEqual(rc.find_sessions(self.relay), ["_docs_session"])
        self.assertEqual(rl.read_state(self.relay / "_docs_session" / "STATE.md"),
                         {"session_name": "docs-1", "work_folder": str(self.work)})

    def test_existing_folder_is_refused_and_untouched(self):
        (self.relay / "_docs_session").mkdir()
        (self.relay / "_docs_session" / "mine.txt").write_text("x", encoding="utf-8")
        before = snapshot(self.relay)
        self.assertIn("already exists", self.problem())
        with self.assertRaises(FileExistsError):
            self.create()
        self.assertEqual(snapshot(self.relay), before)

    def test_folder_name_rule(self):
        for folder in ("_a_session", "_docs_2_session", "_" + "a" * 40 + "_session"):
            with self.subTest(folder=folder):
                self.assertIsNone(self.problem(folder=folder))
        for folder in ("", "docs_session", "_session", "__session", "_Docs_session",
                       "_docs", "_a b_session", "_" + "a" * 41 + "_session",
                       "_../x_session", "_docs_session\n"):
            with self.subTest(folder=folder):
                self.assertIn("Folder name", self.problem(folder=folder))

    def test_session_name_rule(self):
        self.assertIsNone(self.problem(name=""))  # a new session
        for name in ("a b", "x" * 65, "-p", "a\n"):
            with self.subTest(name=name):
                self.assertIn("Session name", self.problem(name=name))

    def test_work_folder_rule(self):
        for work in ("", str(self.root / "gone"), "relative"):
            with self.subTest(work=work):
                self.assertIn("Work folder", self.problem(work=work))

    def test_a_folder_without_git_is_refused_and_nothing_is_created(self):
        parent = self.root / "branches"
        (parent / "one" / ".git").mkdir(parents=True)
        self.assertIn("has no .git", self.problem(work=str(parent)))
        with self.assertRaisesRegex(ValueError, "has no .git"):
            self.create(name="", work=parent)
        self.assertEqual(snapshot(self.relay), {})
        self.assertFalse(self.started.path.exists())

    def test_a_folder_of_another_session_is_refused_and_nothing_is_created(self):
        self.create("_first_session")
        before = snapshot(self.relay)
        self.assertEqual(self.problem(), f"Work folder: {self.work} is already the work folder "
                                         "of _first_session in project Demo.")
        with self.assertRaisesRegex(ValueError, "already the work folder"):
            self.create(name="")
        self.assertEqual(snapshot(self.relay), before)
        self.assertFalse(self.started.path.exists())

    def test_invalid_input_creates_nothing(self):
        with self.assertRaises(ValueError):
            self.create(name="--dangerously-skip-permissions")
        self.assertEqual(snapshot(self.relay), {})

    def test_failure_partway_leaves_only_what_was_there(self):
        (self.relay / "_old_session" / "to_builder").mkdir(parents=True)
        before = snapshot(self.relay)
        for patch in (mock.patch.object(create.os, "rename", side_effect=OSError("no")),
                      mock.patch.object(create, "_write", side_effect=OSError("full"))):
            with patch, self.assertRaises(OSError):
                self.create()
            self.assertEqual(snapshot(self.relay), before)

    def test_a_half_made_session_is_not_listed(self):
        (self.relay / (rc.TEMP_PREFIX + "x") / "to_builder").mkdir(parents=True)
        self.assertEqual(rc.find_sessions(self.relay), [])

    def test_whos_who_line(self):
        self.assertEqual(create.whos_who_line("_docs_session"),
                         "| `_docs_session` (<describe the session>) | "
                         "`_docs_session/to_builder/` | `_docs_session/to_architect/` |")


class StartFreshTests(CreateTest):
    OLD = "6f1c2d3e-4a5b-4c6d-8e7f-0123456789ab"

    def setUp(self):
        super().setUp()
        self.file = self.root / "STATE.md"
        self.started = rl.StartedSessions(self.root / "sessions_started.json")

    def fresh(self, before, old=None):
        self.file.write_bytes(before)
        return create.start_fresh(self.file, old or self.OLD, self.started)

    def test_only_the_session_name_line_changes(self):
        old = self.OLD.encode()
        for before, after in (
                (b"session_name: %s\nwork_folder: w\n\nbody\n", None),
                (b"session_name: %s\r\nwork_folder: w\r\n\r\nmixed\nends \xe9\xff", None),
                (b"\xef\xbb\xbfsession_name: %s\nwork_folder: w\n\n", None),
                (b"note: x\nwork_folder: w\nsession_name: %s", None),
                (b"session_name: %s\n\nsession_name: in the body\n", None),
                (b"Session_Name:%s  \n\n", b"Session_Name: %s\n\n"),
                # The last one counts, as in read_state.
                (b"session_name: x\nsession_name: %s\n\n", None)):
            with self.subTest(before=before):
                new = self.fresh(before.replace(b"%s", old))
                self.assertEqual(self.file.read_bytes(),
                                 (after or before).replace(b"%s", new.encode()))
                self.assertEqual(rl.read_state(self.file)["session_name"], new)

    def test_the_new_id_is_a_uuid_that_is_not_started_yet(self):
        new = self.fresh(b"session_name: %s\n\n" % self.OLD.encode())
        self.assertEqual(str(uuid.UUID(new, version=4)), new)
        self.assertNotEqual(new, self.OLD)
        self.assertFalse(self.started.is_started(new))

    def test_a_file_that_has_changed_since_is_left_alone(self):
        for before in (b"session_name: other\n\n", b"work_folder: w\n\n",
                       b"note: x\n\nsession_name: %s\n" % self.OLD.encode()):
            with self.subTest(before=before), self.assertRaises(ValueError):
                self.fresh(before)
            self.assertEqual(self.file.read_bytes(), before)
        self.assertFalse(self.started.path.exists())

    def test_a_failure_leaves_the_file_as_it_was(self):
        before = b"session_name: %s\n\nbody\n" % self.OLD.encode()
        with mock.patch.object(rl.StartedSessions, "add", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                self.fresh(before)
        with mock.patch.object(create.os, "replace", side_effect=OSError("in use")), \
                mock.patch.object(rl.StartedSessions, "add"):
            with self.assertRaises(OSError):
                self.fresh(before)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual([p.name for p in self.root.iterdir()], ["STATE.md"])


if __name__ == "__main__":
    unittest.main()
