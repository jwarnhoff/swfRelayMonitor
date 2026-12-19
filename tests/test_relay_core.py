"""Tests for relay_core. They use temporary folders only, never the real relay."""

import os
import sys
import tempfile
import time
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
        self.assertEqual([n for n, _ in info.new_messages], ["0001", "0004"])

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
        self.assertEqual(announcer.check(rc.scan_relay(self.root)), [("_s", "0002")])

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
        self.assertEqual(announcer.check(rc.scan_relay(self.root)), [("_b", "0001")])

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

    def test_quiet_hours_default_and_clamp(self):
        path = self.root / "settings.json"
        self.assertEqual(rc.load_settings(path)["quiet_hours"], 3)  # no file
        write(path, '{"interval_seconds": 60}')  # file without a quiet value yet
        self.assertEqual(rc.load_settings(path),
                         {"interval_seconds": 60, "quiet_hours": 3})
        for saved, loaded in ((0, 1), (-5, 1), (1, 1), (7, 7), (24, 24), (25, 24),
                              (999, 24), ("abc", 3), (None, 3)):
            with self.subTest(saved=saved):
                rc.save_settings(path, {"interval_seconds": 60, "quiet_hours": saved})
                settings = rc.load_settings(path)
                self.assertEqual(settings["quiet_hours"], loaded)
                self.assertEqual(settings["interval_seconds"], 60)


class RelayDirTests(TempDirTest):
    def setUp(self):
        super().setUp()
        self.path = self.root / "settings.json"

    def test_reads_relay_dir(self):
        write(self.path, '{"relay_dir": "C:\\\\path\\\\to\\\\relay"}')
        self.assertEqual(rc.load_relay_dir(self.path), "C:\\path\\to\\relay")

    def test_missing_or_unusable_value_is_empty(self):
        self.assertEqual(rc.load_relay_dir(self.path), "")  # no file
        for text in ("{not json", "[]", "{}", '{"relay_dir": null}',
                     '{"relay_dir": 5}', '{"relay_dir": "  "}'):
            with self.subTest(text=text):
                write(self.path, text)
                self.assertEqual(rc.load_relay_dir(self.path), "")

    def test_saving_other_settings_keeps_relay_dir(self):
        write(self.path, '{"relay_dir": "X:/relay", "interval_seconds": 30}')
        rc.save_settings(self.path, {"interval_seconds": 60, "quiet_hours": 4})
        self.assertEqual(rc.load_relay_dir(self.path), "X:/relay")
        self.assertEqual(rc.load_settings(self.path),
                         {"interval_seconds": 60, "quiet_hours": 4})


class QuietTests(TempDirTest):
    HOUR = 3600

    def session(self):
        [session] = rc.scan_relay(self.root)
        return session

    def picked_up(self, status="read", at=None):
        """Write a to_builder message with the given status; return its pickup time."""
        p = write(self.root / "_s" / "to_builder" / "0001_architect_to_s.md",
                  message(status))
        if at is not None:
            os.utime(p, (at, at))
        return os.stat(p).st_mtime

    def reply(self):
        """Write a to_architect message; return its received (creation) time."""
        p = write(self.root / "_s" / "to_architect" / "0001_s_to_architect.md",
                  message("new"))
        return rc.file_times(p)[0]

    def test_quiet_after_x_hours_with_no_reply(self):
        pickup = self.picked_up("read")
        session = self.session()
        self.assertEqual(session.folders["to_builder"].latest_modified, pickup)
        self.assertIsNone(rc.quiet_hours(session, 3, now=pickup + 2.5 * self.HOUR))
        self.assertIsNone(rc.quiet_hours(session, 3, now=pickup + 3 * self.HOUR))
        self.assertEqual(rc.quiet_hours(session, 3, now=pickup + 4.5 * self.HOUR), 4)
        self.assertIsNone(rc.quiet_hours(session, 5, now=pickup + 4.5 * self.HOUR))

    def test_quiet_when_only_reply_is_older_than_pickup(self):
        replied = self.reply()
        # Builder picks up (marks 'done') a message a minute after that old reply.
        pickup = self.picked_up("done", at=replied + 60)
        self.assertEqual(rc.quiet_hours(self.session(), 3, now=pickup + 6 * self.HOUR), 6)

    def test_not_quiet_when_reply_is_newer_than_pickup(self):
        replied = self.reply()
        self.picked_up("read", at=replied - 10 * self.HOUR)  # picked up long before
        self.assertIsNone(rc.quiet_hours(self.session(), 3, now=replied + 20 * self.HOUR))

    def test_not_quiet_when_latest_to_builder_is_new(self):
        pickup = self.picked_up("new")
        self.assertIsNone(rc.quiet_hours(self.session(), 1, now=pickup + 48 * self.HOUR))

    def test_not_quiet_when_latest_to_builder_is_new_but_older_was_read(self):
        write(self.root / "_s" / "to_builder" / "0001_a.md", message("read"))
        p = write(self.root / "_s" / "to_builder" / "0002_a.md", message("new"))
        now = os.stat(p).st_mtime + 48 * self.HOUR
        self.assertIsNone(rc.quiet_hours(self.session(), 1, now=now))

    def test_not_quiet_without_to_builder_messages(self):
        self.reply()
        (self.root / "_t" / "to_builder").mkdir(parents=True)  # empty to_builder
        (self.root / "_t" / "to_architect").mkdir(parents=True)
        later = time.time() + 48 * self.HOUR
        for session in rc.scan_relay(self.root):  # _s has no to_builder folder at all
            with self.subTest(session.name):
                self.assertIsNone(rc.quiet_hours(session, 1, now=later))


if __name__ == "__main__":
    unittest.main()
