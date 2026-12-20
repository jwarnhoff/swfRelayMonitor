"""Tests for the two work-folder checks. Temporary folders only; git is never run."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relay_folders as rf  # noqa: E402
import relay_preflight as pf  # noqa: E402
import relay_projects as rp  # noqa: E402


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class FoldersTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()


class CheckoutTests(FoldersTest):
    def setUp(self):
        super().setUp()
        self.main = self.root / "main"
        write(self.main / ".git" / "HEAD", "ref: refs/heads/main\n")
        git_dir = self.main / ".git" / "worktrees" / "two"
        write(git_dir / "HEAD", "ref: refs/heads/feature/two\n")
        self.worktree = self.root / "branches" / "two"
        write(self.worktree / ".git", f"gitdir: {git_dir.as_posix()}\n")

    def test_main_checkout_passes_and_its_branch_is_read(self):
        self.assertIsNone(rf.checkout_problem(str(self.main)))
        self.assertEqual(pf.branch(str(self.main)), "main")

    def test_worktree_passes_and_its_branch_is_read(self):
        self.assertIsNone(rf.checkout_problem(str(self.worktree)))
        self.assertEqual(pf.branch(str(self.worktree)), "feature/two")

    def test_the_folder_that_holds_the_worktrees_is_refused(self):
        parent = str(self.root / "branches")
        self.assertEqual(
            rf.checkout_problem(parent),
            f"{parent} isn't a git checkout: it has no .git. Pick the worktree folder itself, "
            "for example …\\antigravity_branches\\<branch>, not the folder that holds the "
            "worktrees.")

    def test_a_folder_inside_a_checkout_is_refused(self):
        (self.main / "src").mkdir()
        self.assertIn("has no .git", rf.checkout_problem(str(self.main / "src")))

    def test_a_folder_that_does_not_exist_is_refused(self):
        gone = str(self.root / "gone")
        self.assertEqual(rf.checkout_problem(gone), f"{gone} isn't a folder that exists.")

    def test_a_relative_path_is_refused(self):
        self.assertIn("isn't a full path", rf.checkout_problem("."))


class OwnerTests(FoldersTest):
    """Project A has _one and _two, project B has _one. Each has its own work folder."""

    def setUp(self):
        super().setUp()
        self.projects = [rp.Project(name, str(self.root / name / "_relay")) for name in "AB"]
        for project, session in (("A", "_one"), ("A", "_two"), ("B", "_one")):
            self.session(project, session, self.work(project, session))

    def work(self, project, session):
        return str(self.root / "work" / f"{project}{session}")

    def path(self, project, session):
        return str(self.root / project / "_relay" / session)

    def session(self, project, session, work_folder):
        folder = self.root / project / "_relay" / session
        (folder / "to_builder").mkdir(parents=True, exist_ok=True)
        write(folder / "STATE.md", f"session_name: s\nwork_folder: {work_folder}\n\n")

    def problem(self, work_folder, project="A", session="_new"):
        uses, self.notes = rf.work_folders(self.projects)
        return rf.owner_problem(work_folder, self.path(project, session), uses)

    def test_a_free_folder_passes(self):
        self.assertIsNone(self.problem(self.work("A", "_new")))
        self.assertEqual(self.notes, [])

    def test_folder_of_another_session_in_the_same_project(self):
        folder = self.work("A", "_two")
        self.assertEqual(self.problem(folder),
                         f"{folder} is already the work folder of _two in project A.")

    def test_folder_of_a_session_in_another_project(self):
        # _one exists in both projects: only its own project's _one is the session itself.
        folder = self.work("B", "_one")
        self.assertEqual(self.problem(folder, session="_one"),
                         f"{folder} is already the work folder of _one in project B.")

    def test_the_session_itself_is_ignored(self):
        self.assertIsNone(self.problem(self.work("A", "_one"), session="_one"))

    def test_the_session_itself_is_ignored_if_its_relay_is_listed_twice(self):
        self.projects.append(rp.Project("Again", self.projects[0].relay_dir + os.sep))
        self.assertIsNone(self.problem(self.work("A", "_one"), session="_one"))

    def test_other_ways_to_write_the_same_folder(self):
        folder = self.work("A", "_two")
        Path(folder).mkdir(parents=True)
        ways = [folder + os.sep, os.path.join(folder, "..", "A_two"), folder + os.sep + "."]
        if os.name == "nt":
            ways += [folder.upper(), folder.replace("\\", "/") + "/"]
        for way in ways:
            with self.subTest(way=way):
                self.assertIn("_two in project A", self.problem(way) or "")
                self.session("A", "_two", way)  # and the other way round
                self.assertIn("_two in project A", self.problem(folder) or "")
                self.session("A", "_two", folder)

    def test_an_unreadable_relay_is_skipped_with_a_note(self):
        gone = str(self.root / "gone")
        self.projects.insert(0, rp.Project("Gone", gone))
        self.assertIsNone(self.problem(self.work("A", "_new")))
        [note] = self.notes
        self.assertIn("Gone", note)
        self.assertIn(gone, note)
        self.assertIn("_two", self.problem(self.work("A", "_two")))  # the others still count

    def test_an_unreadable_state_file_is_skipped_with_a_note(self):
        with mock.patch.object(rf.rl, "read_state", return_value=None):
            self.assertIsNone(self.problem(self.work("A", "_two")))
        self.assertEqual(len(self.notes), 3)
        self.assertIn(self.path("A", "_one"), self.notes[0])

    def test_sessions_without_a_usable_work_folder_are_skipped(self):
        (self.root / "A" / "_relay" / "_bare" / "to_builder").mkdir(parents=True)  # no STATE.md
        self.session("A", "_empty", "")
        self.session("A", "_relative", ".")
        self.session("A", "_odd", "C:\\a\0b")
        self.assertIsNone(self.problem(os.getcwd()))
        self.assertEqual(self.notes, [])


if __name__ == "__main__":
    unittest.main()
