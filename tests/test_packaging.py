"""Tests for pyproject.toml."""

import importlib
import sys
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class PyprojectTests(unittest.TestCase):
    def setUp(self):
        with open(ROOT / "pyproject.toml", "rb") as f:
            self.data = tomllib.load(f)

    def test_project(self):
        project = self.data["project"]
        self.assertEqual((project["name"], project["version"]), ("swf-relay-monitor", "0.1.0"))
        self.assertEqual(project["requires-python"], ">=3.12")
        self.assertEqual(project.get("dependencies", []), [])

    def test_every_module_is_listed(self):
        self.assertEqual(sorted(self.data["tool"]["setuptools"]["py-modules"]),
                         sorted(path.stem for path in ROOT.glob("*.py")))

    def test_the_command_exists(self):
        project = self.data["project"]
        commands = {**project.get("scripts", {}), **project.get("gui-scripts", {})}
        self.assertEqual(list(commands), ["relay-monitor"])
        module, _, function = commands["relay-monitor"].partition(":")
        self.assertTrue(callable(getattr(importlib.import_module(module), function)))


if __name__ == "__main__":
    unittest.main()
