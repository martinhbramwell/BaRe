#!/usr/bin/env python3
"""Tests for install_backup_timer.py (BaRe#17). Run: ./test_install_backup_timer.py"""
import getpass
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import install_backup_timer as ibt  # noqa: E402


class Render(unittest.TestCase):
    def setUp(self):
        self.units = ibt.render("benchuser", "/srv/bench/BaRe")

    def test_three_units_all_filled_in(self):
        self.assertEqual(sorted(self.units), ["bare-backup-alert.service", "bare-backup.service", "bare-backup.timer"])
        for text in self.units.values():
            self.assertNotIn("@USER@", text)
            self.assertNotIn("@BARE_DIR@", text)

    def test_backup_runs_as_the_bench_user_and_reports_failure(self):
        s = self.units["bare-backup.service"]
        self.assertIn("User=benchuser", s)
        self.assertIn("ExecStart=/srv/bench/BaRe/handleBackup.sh scheduled", s)
        self.assertIn("OnFailure=bare-backup-alert.service", s)
        self.assertNotIn("/dev/null", s)

    def test_window_is_the_one_bkup_cron_had(self):
        self.assertIn("OnCalendar=Mon..Fri 08..21:00 America/Guayaquil", self.units["bare-backup.timer"])

    def test_calendar_is_valid_for_systemd(self):
        if not shutil.which("systemd-analyze"):
            self.skipTest("no systemd-analyze here")
        r = subprocess.run(["systemd-analyze", "calendar", "Mon..Fri 08..21:00 America/Guayaquil"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_units_pass_systemd_verify(self):
        if not shutil.which("systemd-analyze"):
            self.skipTest("no systemd-analyze here")
        d = tempfile.mkdtemp()
        try:
            for name, text in ibt.render(getpass.getuser()).items():
                with open(os.path.join(d, name), "w") as f:
                    f.write(text)
            r = subprocess.run(["systemd-analyze", "verify", *[os.path.join(d, n) for n in sorted(os.listdir(d))]],
                               capture_output=True, text=True)
            problems = [ln for ln in r.stderr.splitlines() if "bare-backup" in ln and "telegram.env" not in ln]
            self.assertEqual(problems, [], r.stderr)
        finally:
            shutil.rmtree(d)


class Print(unittest.TestCase):
    def test_print_changes_nothing_and_needs_no_root(self):
        r = subprocess.run([os.path.join(HERE, "install_backup_timer.py"), "benchuser", "--print"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("### bare-backup.timer", r.stdout)


if __name__ == "__main__":
    unittest.main()
