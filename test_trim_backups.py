#!/usr/bin/env python3
"""Tests for trim_backups.py and the trimLog.sh wrapper (BaRe#18). Run: ./test_trim_backups.py"""
import datetime
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trim_backups as tb  # noqa: E402

NOW = datetime.datetime(2026, 12, 22, 12, 0, 0)


def name(dt):
    return dt.strftime("%Y%m%d_%H%M%S") + "-erp_example_test.tgz"


def rule(**over):
    return tb.parse(["x", *[f"--{k.replace('_', '-')}={v}" for k, v in over.items()]])


def make_archive(path, good=True):
    if not good:
        with open(path, "wb") as f:
            f.write(b"\x1f\x8b not really gzip")
        return
    with tarfile.open(path, "w:gz") as t:
        data = b"database dump"
        info = tarfile.TarInfo("./x-database.sql.gz")
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))


class Choose(unittest.TestCase):
    def test_recent_window_keeps_the_newest_five(self):
        names = [name(NOW - datetime.timedelta(hours=h)) for h in range(1, 9)]
        keep = tb.choose(names, NOW, rule())
        self.assertEqual(sorted(keep), sorted(names[:5]))

    def test_older_archives_thin_to_one_per_period(self):
        old = NOW - datetime.timedelta(days=20)
        two_same_day = [name(old.replace(hour=9)), name(old.replace(hour=15))]
        keep = tb.choose(two_same_day, NOW, rule(keep_hourly=0, keep_daily=7, keep_weekly=0, keep_monthly=0,
                                                 keep_yearly=0))
        self.assertEqual(list(keep), [two_same_day[1]])   # the newest of that day

    def test_yearly_keeps_one_per_year_for_ever(self):
        names = [name(datetime.datetime(y, 6, 1, 10)) for y in range(2019, 2025)]
        keep = tb.choose(names, NOW, rule())
        self.assertEqual(sorted(keep), sorted(names))

    def test_notes_lines_old_and_new_format(self):
        self.assertEqual(tb.noted("2024_a.tgz#comment\n"), "2024_a.tgz")
        self.assertEqual(tb.noted("2024_a.tgz nightly test\n"), "2024_a.tgz")
        self.assertIsNone(tb.noted("\n"))

    def test_negative_recent_count_is_refused(self):
        with self.assertRaises(SystemExit):
            tb.parse(["x", "--keep-recent=-1"])

    def test_undated_archive_is_never_dropped(self):
        keep = tb.choose(["2024-something.tgz"], NOW, rule(keep_recent=0))
        self.assertEqual(keep, {"2024-something.tgz": "undated"})


class Run(unittest.TestCase):
    def setUp(self):
        self.bkp = tempfile.mkdtemp()
        self.keepers = [name(NOW - datetime.timedelta(hours=h)) for h in range(1, 6)]
        self.extra = [name(NOW - datetime.timedelta(hours=h)) for h in (6, 7)]
        for n in self.keepers + self.extra:
            make_archive(os.path.join(self.bkp, n))
        with open(os.path.join(self.bkp, "NotesForBackups.txt"), "w") as f:
            f.writelines(f"{n} note\n" for n in sorted(self.keepers + self.extra))

    def tearDown(self):
        shutil.rmtree(self.bkp)

    def files(self):
        return sorted(n for n in os.listdir(self.bkp) if n.endswith(".tgz"))

    def test_deletes_the_rest_and_rewrites_the_notes(self):
        self.assertEqual(tb.run(self.bkp, rule(), NOW), 0)
        self.assertEqual(self.files(), sorted(self.keepers))
        with open(os.path.join(self.bkp, "NotesForBackups.txt")) as f:
            self.assertEqual([ln.split()[0] for ln in f], sorted(self.keepers))
        with open(os.path.join(self.bkp, "BACKUP.txt")) as f:
            self.assertEqual(f.read(), self.keepers[0] + "\n")

    def test_one_unreadable_keeper_deletes_nothing(self):
        make_archive(os.path.join(self.bkp, self.keepers[2]), good=False)
        self.assertEqual(tb.run(self.bkp, rule(), NOW), 1)
        self.assertEqual(self.files(), sorted(self.keepers + self.extra))

    def test_dry_run_deletes_nothing(self):
        self.assertEqual(tb.run(self.bkp, tb.parse(["x", "--dry-run"]), NOW), 0)
        self.assertEqual(self.files(), sorted(self.keepers + self.extra))

    def test_trimlog_wrapper_finds_bkp_from_envars(self):
        bench = tempfile.mkdtemp()
        bare = os.path.join(bench, "BaRe")
        os.makedirs(bare)
        for f in ("trimLog.sh", "load_settings.sh", "trim_backups.py", "trim_rule.py"):
            shutil.copy(os.path.join(HERE, f), bare)
        shutil.copytree(self.bkp, os.path.join(bench, "BKP"))
        with open(os.path.join(bare, "envars.sh"), "w") as f:
            # The `read` returns 1, as in the V13 servers' settings files (#27).
            f.write(f'export TARGET_BENCH="{bench}"\nread -r -d "" HOSTS <<EOTH\nx\nEOTH\n')
        r = subprocess.run([os.path.join(bare, "trimLog.sh"), "--dry-run"], capture_output=True, text=True)
        shutil.rmtree(bench)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("to delete", r.stdout)


if __name__ == "__main__":
    unittest.main()
