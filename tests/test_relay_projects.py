"""Tests for the project list. They use temporary folders only."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relay_projects as rp  # noqa: E402


class ProjectsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / "projects.json"
        self.env = self.root / ".env"

    def write(self, data):
        text = data if isinstance(data, str) else json.dumps(data)
        self.path.write_text(text, encoding="utf-8")

    def load(self):
        return rp.load_projects(self.path, self.env, environ={})

    def add(self, name, relay_dir, repo_dir=""):
        rp.add_project(self.path, self.env, name, relay_dir, repo_dir, environ={})


class LoadTests(ProjectsTest):
    def test_loads_projects_in_order(self):
        a, b = str(self.root / "a" / "_relay"), str(self.root / "b" / "_relay")
        self.write([{"name": "A", "relay_dir": a, "repo_dir": str(self.root / "a")},
                    {"name": "B", "relay_dir": b}])
        projects, problem = self.load()
        self.assertIsNone(problem)
        self.assertEqual([(p.name, p.relay_dir, p.repo_dir) for p in projects],
                         [("A", a, str(self.root / "a")), ("B", b, "")])

    def test_relative_paths_are_resolved_against_the_tool_folder(self):
        self.write([{"name": "A", "relay_dir": "../a/_relay", "repo_dir": "../a"}])
        [project], _ = self.load()
        self.assertEqual(project.relay_dir, str(self.root.parent / "a" / "_relay"))
        self.assertEqual(project.repo_dir, str(self.root.parent / "a"))

    def test_env_fallback_when_missing_or_empty(self):
        self.env.write_text("RELAY_DIR=relay\n", encoding="utf-8")
        for data in (None, [], ""):
            with self.subTest(data=data):
                if data is not None:
                    self.write(data)
                projects, problem = self.load()
                self.assertIsNone(problem)
                self.assertEqual([(p.name, p.relay_dir) for p in projects],
                                 [("default", str(self.root / "relay"))])

    def test_env_is_not_used_once_there_are_projects(self):
        self.env.write_text("RELAY_DIR=relay\n", encoding="utf-8")
        self.write([{"name": "A", "relay_dir": "a"}])
        self.assertEqual([p.name for p in self.load()[0]], ["A"])

    def test_nothing_set_up(self):
        self.assertEqual(self.load(), ([], None))

    def test_broken_file_is_reported_and_env_still_works(self):
        self.env.write_text("RELAY_DIR=relay\n", encoding="utf-8")
        for text in ("{not json", '{"a": 1}', '"text"'):
            with self.subTest(text=text):
                self.write(text)
                projects, problem = self.load()
                self.assertEqual([p.name for p in projects], ["default"])
                self.assertIn("projects.json", problem)

    def test_unusable_entries_are_skipped_and_reported(self):
        self.write([{"name": "A", "relay_dir": "a"}, {"name": "no folder"}, "text",
                    {"name": "a", "relay_dir": "same name"}, {"name": "B", "relay_dir": "b"}])
        projects, problem = self.load()
        self.assertEqual([p.name for p in projects], ["A", "B"])
        self.assertIn("3", problem)


class AddTests(ProjectsTest):
    def test_adds_to_the_end_and_keeps_the_rest_as_written(self):
        first = {"name": "A", "relay_dir": "../a", "note": "mine"}
        self.write([first])
        self.add("B", str(self.root / "b"), str(self.root))
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         [first, {"name": "B", "relay_dir": str(self.root / "b"),
                                  "repo_dir": str(self.root)}])

    def test_first_added_project_does_not_hide_the_one_from_env(self):
        self.env.write_text("RELAY_DIR=relay\n", encoding="utf-8")
        self.add("B", str(self.root / "b"))
        self.assertEqual([(p.name, p.relay_dir) for p in self.load()[0]],
                         [("default", str(self.root / "relay")), ("B", str(self.root / "b"))])

    def test_name_rules(self):
        self.write([{"name": "Alpha", "relay_dir": "a"}])
        projects, _ = self.load()
        for name in ("", "   ", "alpha", "two\nlines", "x" * 61):
            with self.subTest(name=name):
                self.assertIsNotNone(rp.name_problem(name, projects))
                with self.assertRaises(rp.RegistryError):
                    self.add(name, str(self.root / "b"))
        self.assertIsNone(rp.name_problem("Beta project", projects))

    def test_a_broken_file_is_never_overwritten(self):
        self.write("{not json")
        with self.assertRaises(rp.RegistryError):
            self.add("B", str(self.root / "b"))
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{not json")

    def test_find_by_relay(self):
        self.write([{"name": "A", "relay_dir": "a"}])
        projects, _ = self.load()
        self.assertEqual(rp.find_by_relay(projects, self.root / "a").name, "A")
        self.assertIsNone(rp.find_by_relay(projects, self.root / "b"))


class ArchitectFieldTests(ProjectsTest):
    def test_defaults(self):
        self.write([{"name": "A", "relay_dir": "a"}])
        [project], _ = self.load()
        self.assertEqual((project.architect_session_id, project.architect_name,
                          project.architect_prompt_file, project.architect_mode,
                          project.architect_started),
                         ("", "A-architect", "", "default", False))

    def test_values_as_written(self):
        self.write([{"name": "A", "relay_dir": "a", "architect_session_id": "x",
                     "architect_name": "boss", "architect_prompt_file": "../p.md",
                     "architect_mode": "plan", "architect_started": True}])
        [project], _ = self.load()
        self.assertEqual((project.architect_session_id, project.architect_name,
                          project.architect_prompt_file, project.architect_mode,
                          project.architect_started),
                         ("x", "boss", str(self.root.parent / "p.md"), "plan", True))

    def test_update_changes_only_that_entry(self):
        other = {"name": "B", "relay_dir": "../b", "note": "mine"}
        self.write([other, {"name": "A", "relay_dir": "../a", "repo_dir": "../r"}])
        rp.update_project(self.path, "A", {"architect_mode": "plan"})
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         [other, {"name": "A", "relay_dir": "../a", "repo_dir": "../r",
                                  "architect_mode": "plan"}])

    def test_update_refuses_a_broken_file_or_unknown_project(self):
        with self.assertRaises(rp.RegistryError):
            rp.update_project(self.path, "A", {})
        self.write("{not json")
        with self.assertRaises(rp.RegistryError):
            rp.update_project(self.path, "A", {})
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{not json")


class FindRelayTests(ProjectsTest):
    def test_folder_with_a_session_or_routing_file(self):
        (self.root / "one" / "_s" / "to_builder").mkdir(parents=True)
        (self.root / "two").mkdir()
        (self.root / "two" / "ROUTING.md").write_text("x", encoding="utf-8")
        for name in ("one", "two"):
            self.assertEqual(rp.find_relay(self.root / name), str(self.root / name))

    def test_project_folder_that_contains_a_relay(self):
        (self.root / "p" / "_relay" / "_s" / "to_architect").mkdir(parents=True)
        self.assertEqual(rp.find_relay(self.root / "p"), str(self.root / "p" / "_relay"))

    def test_not_a_relay(self):
        (self.root / "empty" / "_relay").mkdir(parents=True)
        self.assertIsNone(rp.find_relay(self.root / "empty"))
        self.assertIsNone(rp.find_relay(self.root / "gone"))


if __name__ == "__main__":
    unittest.main()
