#!/usr/bin/env python3
"""Restore tests without MariaDB or a bench. Run: ./test_restore_backup.py"""
import argparse
import contextlib
import gzip
import io
import json
import os
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock

import restore_archive as arc
import restore_backup
import restore_database as dbs

HERE = os.path.dirname(os.path.abspath(__file__))
SITE, UID = "erp.new.test", "20261224_120000-erp_old_test"
DUMP = "CREATE TABLE `a` (\n);\nCREATE TABLE `b` (\n);\n-- Dump completed on 2026-12-24\n"
DDL = "DROP TABLE IF EXISTS `v`; CREATE OR REPLACE VIEW `v` AS select `_old`.`a`.`x` from `_old`.`a`; \n"


def add(tar, name, data):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


def tar_of(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for name, text in files.items():
            add(tar, name, text.encode())
    return out.getvalue()


class Restore(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bench = temp.name
        self.site = os.path.join(self.bench, "sites", SITE)
        self.bkp = os.path.join(self.bench, "BKP")
        for folder in (self.site, self.bkp, os.path.join(self.bench, "apps/erpnext/erpnext")):
            os.makedirs(folder)
        self.config = os.path.join(self.site, "site_config.json")
        with open(self.config, "w") as f:
            json.dump({"db_name": "_new", "db_password": "mine", "extra": 1}, f)
        with open(os.path.join(self.bench, "apps/erpnext/erpnext/__init__.py"), "w") as f:
            f.write("__version__ = '13.41.3'\n")
        self.env = {"TARGET_BENCH": self.bench, "ERPNEXT_SITE_URL": SITE}

    def archive(self, dump=DUMP, version="erpnext 13.40.0", private="./erp.old.test/private/files/", leave_out=None):
        parts = {"-database.sql.gz": gzip.compress(dump.encode()),
                 "-files.tar": tar_of({"./erp.old.test/public/files/sub/p.txt": "pub"}),
                 "-private-files.tar": tar_of({private + "ddlViews.sql": DDL, private + "erpnextVersion.txt": version}),
                 "-site_config_backup.json": json.dumps(
                     {"db_name": "_old", "db_password": "theirs", "host_name": "https://erp.old.test"}).encode()}
        with tarfile.open(os.path.join(self.bkp, "x.tgz"), "w:gz") as tar:
            for part, data in parts.items():
                if part != leave_out:
                    add(tar, f"./{UID}{part}", data)

    def restore(self, live=False, answer=SITE, archive="x.tgz", running=False, replicating=False, **env):
        """Runs a restore with the database and services replaced; returns the calls made on the database."""
        calls = mock.MagicMock()
        calls.check.return_value = (2, ["v"])
        self.commands = []
        with mock.patch.multiple(dbs, save_current=calls.save, load=calls.load, restore_views=calls.views,
                                 check=calls.check, replication_running=lambda root: replicating), \
             mock.patch.object(restore_backup.Site, "erpnext_runs", lambda s: running), \
             mock.patch.object(restore_backup, "run", lambda *c, cwd=None: self.commands.append(" ".join(c))), \
             mock.patch.object(restore_backup, "set_password", calls.password), \
             mock.patch("sys.stdin", io.StringIO(answer + "\n")), contextlib.redirect_stdout(io.StringIO()):
            self.calls = calls
            restore_backup.restore(argparse.Namespace(archive=archive, live=live), dict(self.env, **env))
        return calls

    def refused(self, words, **how):
        with self.assertRaisesRegex(arc.RestoreError, words):
            self.restore(**how)
        self.calls.load.assert_not_called()
        self.calls.save.assert_not_called()

    def test_replica_reseed_saves_first_and_never_starts_erpnext(self):
        self.archive()
        calls = self.restore()
        self.assertEqual([c[0] for c in calls.mock_calls], ["save", "load", "views", "check"])
        self.assertEqual(self.commands, [])
        self.assertEqual(open(os.path.join(self.site, "public/files/sub/p.txt")).read(), "pub")
        self.assertTrue(os.path.isfile(os.path.join(self.site, "private/files/ddlViews.sql")))
        self.assertEqual(json.load(open(self.config))["db_password"], "mine")
        self.assertEqual([n for n in os.listdir(self.bkp) if n.startswith(".restore")], [])

    def test_live_stops_migrates_and_starts(self):
        self.archive(private="home/x/bench/sites/erp.old.test/private/files/")      # V16 layout
        self.restore(live=True)
        self.assertIn("stop", self.commands[0])
        self.assertIn("migrate", self.commands[1])
        self.assertIn("start", self.commands[3])

    def test_refusals_touch_nothing(self):
        self.refused("archive not found")
        self.refused("BACKUP.txt", archive=None)
        self.archive()
        self.refused("not confirmed", answer="yes")
        self.refused("ERPNext is running", running=True)
        self.refused("STOP SLAVE", replicating=True)
        self.archive(version="erpnext 16.50.0")
        self.refused("V16")
        self.archive(dump="CREATE TABLE `a` (\n);\n")
        self.refused("incomplete")
        self.archive(leave_out="-files.tar")
        self.refused("lacks -files.tar")
        self.archive(private="./erp.old.test/private/files/../../../../")
        self.refused("unsafe path")

    def test_site_config_switches(self):
        self.archive()
        self.restore(RESTORE_SITE_CONFIG="yes", KEEP_SITE_PASSWORD="yes")
        config = json.load(open(self.config))
        self.assertEqual(config, {"db_name": "_new", "db_password": "mine", "host_name": f"https://{SITE}"})
        self.assertEqual(len([n for n in os.listdir(self.site) if n.startswith("site_config_")]), 1)
        calls = self.restore(RESTORE_SITE_CONFIG="yes", KEEP_SITE_PASSWORD="no")
        self.assertEqual(calls.password.call_args[0][1:], ("_new", "theirs"))

    def test_failed_load_says_where_the_old_database_is(self):
        self.archive()
        with mock.patch.object(restore_backup, "restore_config", side_effect=arc.RestoreError("boom")):
            with self.assertRaisesRegex(arc.RestoreError, "NOT USABLE NOW.*before-restore-"):
                self.restore()

    def test_views_are_renamed_to_this_database(self):
        root = mock.MagicMock()
        dbs.restore_views(root, "_new", DDL, "_old")
        sent = root.feed.call_args[0][1][0].decode()
        self.assertIn("from `_new`.`a`", sent)
        self.assertNotIn("_old", sent)

    def test_missing_table_view_or_wrong_owner_fails(self):
        for tables, views, words in ((3, [["v", "root@localhost"]], "3 tables"), (2, [], "views expected"),
                                     (2, [["v", "x@%"]], "belongs to")):
            root = mock.MagicMock()
            root.sql.side_effect = [[["2"]], views, [["1"]]]
            with self.assertRaisesRegex(arc.RestoreError, words):
                dbs.check(root, "_new", tables, ["v"])

    def test_root_password_is_never_on_the_command_line(self):
        root = dbs.Root("s3cret")
        self.assertNotIn("s3cret", " ".join(root.command("mysql", "-e", "x")))
        self.assertEqual(root.env["MYSQL_PWD"], "s3cret")
        self.assertEqual(dbs.Root("").command("mysql")[0], "sudo")

    def test_wrapper_exits_1_when_the_archive_is_missing(self):
        bare = os.path.join(self.bench, "BaRe")
        os.makedirs(bare)
        for name in ("handleRestore.sh", "utils.sh", "load_settings.sh", "restore_backup.py", "restore_archive.py", "restore_database.py"):
            os.symlink(os.path.join(HERE, name), os.path.join(bare, name))
        with open(os.path.join(bare, "envars.sh"), "w") as f:
            f.write(f'export ERPNEXT_SITE_URL="{SITE}"\nexport TARGET_BENCH="{self.bench}"\nexport MYPWD=""\n')
        done = subprocess.run([os.path.join(bare, "handleRestore.sh"), "no.tgz"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("archive not found", done.stderr)


if __name__ == "__main__":
    unittest.main()
