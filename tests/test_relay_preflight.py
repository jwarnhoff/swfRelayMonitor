"""Tests for what the pre-flight panel shows. Temporary folders only; git is never run."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relay_preflight as pf  # noqa: E402


class TempDirTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def write(self, path, text):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class ReadJobTests(TempDirTest):
    def job(self, text):
        return pf.read_job(self.write("0007_architect_to_s.md", text))

    def test_header_fields_and_first_20_body_lines(self):
        body = "".join(f"line {n}\n" for n in range(1, 31))
        job = self.job("from: architect\nto: _s\nSent: 2026-01-31 09:00\ntype: note\n"
                       f"re: plan: part 2\nstatus: new\n\n{body}")
        self.assertEqual(job.header["from"], "architect")
        self.assertEqual(job.header["sent"], "2026-01-31 09:00")
        self.assertEqual(job.header["type"], "note")
        self.assertEqual(job.header["re"], "plan: part 2")
        self.assertEqual(job.body.split("\n"), [f"line {n}" for n in range(1, 21)])

    def test_short_body_and_no_body(self):
        self.assertEqual(self.job("status: new\n\none\n\ntwo\n").body, "one\n\ntwo")
        self.assertEqual(self.job("status: new\n").body, "")

    def test_tools_line(self):
        self.assertEqual(self.job("status: new\ntools: git, pytest\n\n").header["tools"],
                         "git, pytest")
        self.assertNotIn("tools", self.job("status: new\n\ntools: in the body\n").header)

    def test_very_long_line_is_cut(self):
        self.assertLess(len(self.job("status: new\n\n" + "x" * 100_000).body), 2000)

    def test_unreadable_file(self):
        self.assertIsNone(pf.read_job(self.root / "gone.md"))

    def test_summary_line(self):
        job = self.job("from: architect\ntype: note\nstatus: new\n\n")
        self.assertEqual(pf.job_line("0007", job),
                         "#0007   from: architect   sent: ?   type: note   re: ?")


class BranchTests(TempDirTest):
    COMMIT = "0123456789abcdef0123456789abcdef01234567"

    def test_git_folder(self):
        self.write("work/.git/HEAD", "ref: refs/heads/feature/one\n")
        self.assertEqual(pf.branch(self.root / "work"), "feature/one")

    def test_worktree(self):
        git_dir = self.root / "main" / ".git" / "worktrees" / "two"
        self.write(git_dir / "HEAD", "ref: refs/heads/two\n")
        self.write("work/.git", f"gitdir: {git_dir.as_posix()}\n")
        self.assertEqual(pf.branch(self.root / "work"), "two")

    def test_worktree_with_a_relative_path(self):
        self.write("main/.git/worktrees/two/HEAD", "ref: refs/heads/two\n")
        self.write("work/.git", "gitdir: ../main/.git/worktrees/two\n")
        self.assertEqual(pf.branch(self.root / "work"), "two")

    def test_detached_head(self):
        self.write("work/.git/HEAD", self.COMMIT + "\n")
        self.assertEqual(pf.branch(self.root / "work"), "detached 01234567")

    def test_not_a_git_folder(self):
        (self.root / "work").mkdir()
        self.assertEqual(pf.branch(self.root / "work"), "not a git folder")

    def test_unreadable_git_data(self):
        self.write("a/.git", "nonsense\n")
        self.write("b/.git", "gitdir: ../gone\n")
        self.write("c/.git/HEAD", "ref: refs/heads/.invalid\n")  # git's reftable format
        for name in "abc":
            with self.subTest(name=name):
                self.assertEqual(pf.branch(self.root / name), "unknown branch")


if __name__ == "__main__":
    unittest.main()
