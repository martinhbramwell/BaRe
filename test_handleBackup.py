#!/usr/bin/env python3
"""handleBackup.sh against a stub bench (BaRe#13, BaRe#15).

The stub `bench` writes the four backup files into --backup-path, the way V13
and V16 both do; the stub bench Python stands in for site_views.py.
Run: ./test_handleBackup.py
"""
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = "erp.example.test"
UID = "20261221_101500-erp_example_test"

STUB_BENCH = r"""#!/usr/bin/env bash
set -e
[[ "$1" == "version" ]] && { echo "frappe 13.58.0"; echo "erpnext 13.41.3"; exit 0; }
[[ -n "$STUB_BENCH_FAIL" ]] && { echo "boom" >&2; exit 1; }
# bench --site S backup --with-files --backup-path W
[[ "$1 $3 $4 $5" == "--site backup --with-files --backup-path" ]] || { echo "unexpected: $*" >&2; exit 3; }
W="$6"; S="$2"
echo "db" | gzip > "$W/__UID__-database.sql.gz"
echo "pub" > "$W/__UID__-files.tar"
echo "{}" > "$W/__UID__-site_config_backup.json"
if [[ -n "$STUB_NO_VIEWS_IN_FILES" ]]; then rm "sites/$S/private/files/ddlViews.sql"; fi
# V13 runs `tar -cf <path> ./<site>/private/files` from sites/; V16's entries carry the full
# bench path instead (proven on erp2). The archive check must find ddlViews.sql in both.
tar -cf "$W/__UID__-private-files.tar" -C sites "./$S/private/files"
"""

STUB_PYTHON = r"""#!/usr/bin/env bash
# site_views.py dump <site_dir> <out>
set -e
for i in 1 2 3 4; do echo "DROP TABLE IF EXISTS \`v$i\`; CREATE OR REPLACE VIEW \`v$i\` AS select 1; "; done > "$4"
echo "${STUB_VIEWS_PRINT:-4}"
"""


def write_exec(path, text):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, 0o755)


class HandleBackup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.bench = os.path.join(self.tmp, "bench")
        os.makedirs(os.path.join(self.bench, "sites", SITE, "private", "files"))
        os.makedirs(os.path.join(self.bench, "env", "bin"))
        write_exec(os.path.join(self.bench, "env", "bin", "python"), STUB_PYTHON)
        stubs = os.path.join(self.tmp, "stubs")
        os.makedirs(stubs)
        write_exec(os.path.join(stubs, "bench"), STUB_BENCH.replace("__UID__", UID))
        self.bare = os.path.join(self.tmp, "BaRe")
        os.makedirs(self.bare)
        for name in ("handleBackup.sh", "utils.sh", "load_settings.sh", "site_views.py"):
            shutil.copy(os.path.join(HERE, name), self.bare)
        with open(os.path.join(self.bare, "envars.sh"), "w") as f:
            f.write('export ERPNEXT_SITE_URL="%s"\nexport TARGET_BENCH="%s"\n' % (SITE, self.bench))
        self.env = dict(os.environ, PATH=stubs + os.pathsep + os.environ["PATH"])
        self.bkp = os.path.join(self.bench, "BKP")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def run_backup(self, *args, **extra_env):
        env = dict(self.env, **extra_env)
        return subprocess.run(
            [os.path.join(self.bare, "handleBackup.sh"), *args],
            cwd=self.tmp, env=env, capture_output=True, text=True,
        )

    def test_success_writes_checked_archive_and_pointers(self):
        r = self.run_backup("nightly test")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        archive = os.path.join(self.bkp, UID + ".tgz")
        with tarfile.open(archive) as t:
            names = sorted(t.getnames())
        self.assertEqual(names, sorted("./%s%s" % (UID, s) for s in (
            "-database.sql.gz", "-files.tar", "-private-files.tar", "-site_config_backup.json")))
        self.assertEqual(open(os.path.join(self.bkp, "BACKUP.txt")).read(), UID + ".tgz\n")
        self.assertEqual(open(os.path.join(self.bkp, "NotesForBackups.txt")).read(),
                         UID + ".tgz nightly test\n")
        self.assertEqual(sorted(os.listdir(self.bkp)), sorted(["BACKUP.txt", "NotesForBackups.txt", UID + ".tgz"]))
        files = os.path.join(self.bench, "sites", SITE, "private", "files")
        self.assertEqual(open(os.path.join(files, "erpnextVersion.txt")).read(), "erpnext 13.41.3\n")

    def add_settings(self, text):
        with open(os.path.join(self.bare, "envars.sh"), "a") as f:
            f.write(text)

    def test_v13_settings_file_with_read_heredoc_loads(self):
        """`read -d ''` returns 1 though it worked; an unset variable is no error either (#27)."""
        self.add_settings("read -r -d '' HOSTS <<EOTH\n[ {} ]\nEOTH\nexport OTHER=${NEVER_SET}\n")
        r = self.run_backup("c")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_failures_after_the_settings_still_stop_the_backup(self):
        self.add_settings("read -r -d '' HOSTS <<EOTH\nx\nEOTH\n")
        r = self.run_backup("c", STUB_BENCH_FAIL="1")
        self.assertEqual(r.returncode, 1)
        self.assertFalse(os.path.exists(os.path.join(self.bkp, "BACKUP.txt")))

    def test_settings_file_with_a_syntax_error_stops(self):
        self.add_settings("if then\n")
        r = self.run_backup("c")
        self.assertEqual(r.returncode, 1)
        self.assertIn("cannot be loaded", r.stderr)
        self.assertFalse(os.path.exists(self.bkp))

    def test_missing_envars_stops_and_names_the_example(self):
        os.remove(os.path.join(self.bare, "envars.sh"))
        r = self.run_backup("c")
        self.assertEqual(r.returncode, 1)
        self.assertIn("envars.example.sh", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(self.bkp))

    def test_envars_is_ignored_and_the_example_tracked(self):
        ignored = subprocess.run(["git", "-C", HERE, "check-ignore", "-q", "envars.sh"])
        self.assertEqual(ignored.returncode, 0, "envars.sh must be in .gitignore (#19)")
        tracked = subprocess.run(["git", "-C", HERE, "ls-files", "--error-unmatch", "envars.example.sh"],
                                 capture_output=True)
        self.assertEqual(tracked.returncode, 0, "envars.example.sh must be tracked")

    def test_no_comment_is_refused(self):
        r = self.run_backup()
        self.assertEqual(r.returncode, 1)
        self.assertFalse(os.path.exists(self.bkp))

    def test_failed_bench_backup_exits_1_and_records_nothing(self):
        r = self.run_backup("c", STUB_BENCH_FAIL="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("bench backup failed", r.stderr)
        self.assertEqual(os.listdir(self.bkp), [])

    def test_view_count_mismatch_exits_1_and_records_nothing(self):
        r = self.run_backup("c", STUB_VIEWS_PRINT="5")
        self.assertEqual(r.returncode, 1)
        self.assertIn("the archive holds 4 views, the database 5", r.stderr)
        self.assertEqual(os.listdir(self.bkp), [])

    def test_views_missing_from_private_files_exits_1(self):
        r = self.run_backup("c", STUB_NO_VIEWS_IN_FILES="1")
        self.assertEqual(r.returncode, 1)
        self.assertIn("hold no ddlViews.sql", r.stderr)
        self.assertEqual(os.listdir(self.bkp), [])

    def test_earlier_pointers_survive_a_failure(self):
        os.makedirs(self.bkp)
        for name, text in (("BACKUP.txt", "old.tgz\n"), ("NotesForBackups.txt", "old.tgz first\n")):
            with open(os.path.join(self.bkp, name), "w") as f:
                f.write(text)
        self.assertEqual(self.run_backup("c", STUB_BENCH_FAIL="1").returncode, 1)
        self.assertEqual(open(os.path.join(self.bkp, "BACKUP.txt")).read(), "old.tgz\n")
        self.assertEqual(open(os.path.join(self.bkp, "NotesForBackups.txt")).read(), "old.tgz first\n")


if __name__ == "__main__":
    unittest.main()
