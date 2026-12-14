"""Tests for relay_core. They use temporary folders only, never the real relay."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import relay_core as rc  # noqa: E402


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def message(status, extra_header="", body="## Body\n\nstatus: done\n"):
    return ("from: _s\nto: architect\ntype: stop-report\n" + extra_header
            + f"status: {status}\n\n" + body)


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class ReadStatusTests(TempDirTest):
    def test_good_header(self):
        for status in ("new", "read", "done"):
            p = write(self.root / f"0001_{status}.md", message(status))
            self.assertEqual(rc.read_status(p), status)

    def test_status_case_and_spaces(self):
        p = write(self.root / "0001_x.md", "from: a\nStatus:   NEW  \n\nbody\n")
        self.assertEqual(rc.read_status(p), "new")

    def test_body_is_not_read(self):
        # A status line in the body must not count: the header ends at the blank line.
        p = write(self.root / "0001_x.md", "from: a\nto: b\n\nstatus: new\n")
        self.assertEqual(rc.read_status(p), "?")

    def test_header_only_file(self):
        p = write(self.root / "0001_x.md", "from: a\nstatus: read")
        self.assertEqual(rc.read_status(p), "read")

    def test_missing_header(self):
        cases = {
            "empty": "",
            "starts_blank": "\nstatus: new\n",
            "body_only": "## Just a body\n\nText.\n",
            "no_status_line": "from: a\nto: b\n\nstatus: new\n",
        }
        for name, text in cases.items():
            with self.subTest(name):
                p = write(self.root / f"0001_{name}.md", text)
                self.assertEqual(rc.read_status(p), "?")

    def test_missing_file(self):
        self.assertEqual(rc.read_status(self.root / "nope.md"), "?")

    def test_broken_header(self):
        cases = {
            "not_key_value": "from: a\nthis line has no colon\nstatus: new\n\n",
            "empty_key": "from: a\n: new\nstatus: new\n\n",
            "unknown_status": "from: a\nstatus: maybe\n\n",
            "empty_status": "from: a\nstatus:\n\n",
            "never_ends": "".join(f"k{i}: v\n" for i in range(100)) + "status: new\n",
            "huge_line": "from: " + "x" * 5000 + "\nstatus: new\n\n",
        }
        for name, text in cases.items():
            with self.subTest(name):
                p = write(self.root / f"0001_{name}.md", text)
                self.assertEqual(rc.read_status(p), "?")

    def test_binary_garbage_does_not_crash(self):
        p = self.root / "0001_bin.md"
        p.write_bytes(b"\xff\xfe\x00\x81status: new\n\n")
        self.assertEqual(rc.read_status(p), "?")

    def test_byte_order_mark(self):
        p = self.root / "0001_bom.md"
        p.write_bytes("﻿status: new\n\nbody".encode("utf-8"))
        self.assertEqual(rc.read_status(p), "new")


class LatestMessageTests(TempDirTest):
    def test_picks_highest_number_not_name_or_date(self):
        folder = self.root / "to_architect"
        write(folder / "0002__s_to_architect_2026-12-20.md", message("read"))
        write(folder / "0010__s_to_architect_2026-12-01.md", message("new"))
        write(folder / "0009__s_to_architect_2026-12-30.md", message("read"))
        number, path = rc.latest_message(folder)
        self.assertEqual(number, "0010")
        self.assertEqual(path.name, "0010__s_to_architect_2026-12-01.md")

    def test_ignores_non_message_files(self):
        folder = self.root / "to_builder"
        write(folder / "0003_architect_to_s_2026-12-13.md", message("read"))
        write(folder / "9999_notes.txt", "x")
        write(folder / "README.md", "x")
        write(folder / "12_short.md", "x")
        (folder / "0500_a_folder.md").mkdir()
        self.assertEqual(rc.latest_message(folder)[0], "0003")

    def test_empty_and_missing_folder(self):
        (self.root / "empty").mkdir()
        self.assertIsNone(rc.latest_message(self.root / "empty"))
        self.assertIsNone(rc.latest_message(self.root / "missing"))

    def test_scan_folder_reports_latest(self):
        folder = self.root / "to_architect"
        write(folder / "0001_a.md", message("read"))
        write(folder / "0002_a.md", "broken header\n\n")
        info = rc.scan_folder(folder)
        self.assertEqual(info.latest_number, "0002")
        self.assertEqual(info.latest_status, "?")
        self.assertIsNotNone(info.latest_created)


class CountNewTests(TempDirTest):
    def test_counts_only_new(self):
        folder = self.root / "to_architect"
        write(folder / "0001_a.md", message("new"))
        write(folder / "0002_a.md", message("read"))
        write(folder / "0003_a.md", message("done"))
        write(folder / "0004_a.md", message("new"))
        write(folder / "0005_a.md", "no header at all")
        write(folder / "0006_a.md", "from: a\nto: b\n\nstatus: new\n")  # 'new' in body only
        self.assertEqual(rc.count_new(folder), 2)
        info = rc.scan_folder(folder)
        self.assertEqual(info.new_count, 2)
        self.assertEqual([n for n, _, _ in info.new_messages], ["0001", "0004"])

    def test_empty_folder(self):
        (self.root / "f").mkdir()
        self.assertEqual(rc.count_new(self.root / "f"), 0)


class FindSessionsTests(TempDirTest):
    def test_finds_sessions_and_skips_others(self):
        (self.root / "_p18_session" / "to_architect").mkdir(parents=True)
        (self.root / "_p18_session" / "to_builder").mkdir(parents=True)
        (self.root / "_only_builder" / "to_builder").mkdir(parents=True)
        (self.root / "_to_delete" / "to_architect").mkdir(parents=True)
        (self.root / "_to_delete" / "phase18").mkdir(parents=True)
        (self.root / "not_a_session" / "other").mkdir(parents=True)
        write(self.root / "to_architect", "a file, not a folder")
        write(self.root / "_file_session" / "to_architect", "a file, not a folder")
        self.assertEqual(rc.find_sessions(self.root), ["_only_builder", "_p18_session"])

    def test_new_sessions_appear_on_next_check(self):
        (self.root / "_a" / "to_architect").mkdir(parents=True)
        self.assertEqual(rc.find_sessions(self.root), ["_a"])
        (self.root / "_b" / "to_builder").mkdir(parents=True)
        self.assertEqual(rc.find_sessions(self.root), ["_a", "_b"])

    def test_missing_relay_raises(self):
        with self.assertRaises(OSError):
            rc.find_sessions(self.root / "missing")

    def test_scan_relay_marks_absent_folder(self):
        write(self.root / "_s" / "to_builder" / "0001_a.md", message("read"))
        [session] = rc.scan_relay(self.root)
        self.assertIsNone(session.folders["to_architect"])
        self.assertEqual(session.folders["to_builder"].latest_number, "0001")

    def test_scan_does_not_change_files(self):
        p = write(self.root / "_s" / "to_architect" / "0001_a.md", message("new"))
        before = (p.read_bytes(), os.stat(p).st_mtime_ns)
        rc.scan_relay(self.root)
        self.assertEqual((p.read_bytes(), os.stat(p).st_mtime_ns), before)


class AnnouncerTests(TempDirTest):
    def arch(self, session):
        return self.root / session / "to_architect"

    def test_first_check_announces_nothing(self):
        write(self.arch("_s") / "0001_a.md", message("new"))
        announcer = rc.Announcer()
        self.assertEqual(announcer.check(rc.scan_relay(self.root)), [])

    def test_announces_each_new_message_once(self):
        write(self.arch("_s") / "0001_a.md", message("new"))
        announcer = rc.Announcer()
        announcer.check(rc.scan_relay(self.root))  # start-up: already there

        write(self.arch("_s") / "0002_a.md", message("new"))
        fresh = announcer.check(rc.scan_relay(self.root))
        self.assertEqual([(s, n) for s, n, _ in fresh], [("_s", "0002")])

        # Still 'new' on the next checks: not announced again.
        self.assertEqual(announcer.check(rc.scan_relay(self.root)), [])
        self.assertEqual(announcer.check(rc.scan_relay(self.root)), [])

    def test_ignores_builder_and_non_new(self):
        announcer = rc.Announcer()
        announcer.check([])  # start-up check on an empty relay
        write(self.root / "_s" / "to_builder" / "0001_a.md", message("new"))
        write(self.arch("_s") / "0001_a.md", message("read"))
        self.assertEqual(announcer.check(rc.scan_relay(self.root)), [])

    def test_new_session_is_announced(self):
        write(self.arch("_a") / "0001_a.md", message("read"))
        announcer = rc.Announcer()
        announcer.check(rc.scan_relay(self.root))
        write(self.arch("_b") / "0001_b.md", message("new"))
        fresh = announcer.check(rc.scan_relay(self.root))
        self.assertEqual([(s, n) for s, n, _ in fresh], [("_b", "0001")])

    def test_status_flipping_back_to_new_is_not_reannounced(self):
        p = write(self.arch("_s") / "0001_a.md", message("read"))
        announcer = rc.Announcer()
        announcer.check(rc.scan_relay(self.root))
        p.write_text(message("new"), encoding="utf-8")
        self.assertEqual(len(announcer.check(rc.scan_relay(self.root))), 1)
        p.write_text(message("read"), encoding="utf-8")
        announcer.check(rc.scan_relay(self.root))
        p.write_text(message("new"), encoding="utf-8")
        self.assertEqual(announcer.check(rc.scan_relay(self.root)), [])


class SettingsTests(TempDirTest):
    def test_default_clamp_and_round_trip(self):
        path = self.root / "settings.json"
        self.assertEqual(rc.load_settings(path)["interval_seconds"], 30)
        write(path, "{not json")
        self.assertEqual(rc.load_settings(path)["interval_seconds"], 30)
        rc.save_settings(path, {"interval_seconds": 2})
        self.assertEqual(rc.load_settings(path)["interval_seconds"], 5)
        rc.save_settings(path, {"interval_seconds": 9999})
        self.assertEqual(rc.load_settings(path)["interval_seconds"], 600)
        rc.save_settings(path, {"interval_seconds": 90})
        self.assertEqual(rc.load_settings(path)["interval_seconds"], 90)


if __name__ == "__main__":
    unittest.main()
