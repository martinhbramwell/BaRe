#!/usr/bin/env python3
"""The database side of a restore (BaRe#16), as MariaDB root.

Not `bench restore`: it loads as the site's user and ignores mysql's exit status, so views owned by
root@localhost, and everything after them in the dump, were lost without a word (LSKB#98).
Root is reached with MYPWD where root has a password (V13 servers), else through sudo (V16).
The site keeps its own database name, user and password: the user's rights survive the drop.
"""
import gzip
import os
import re
import shutil
import subprocess

from restore_archive import RestoreError


class Root:
    def __init__(self, password):
        self.env = dict(os.environ)
        if password:
            self.prefix, self.login = [], ["--no-defaults", "-uroot"]
            self.env["MYSQL_PWD"] = password        # not on the command line, where `ps` shows it
        else:
            self.prefix, self.login = ["sudo"], []

    def command(self, tool, *args):
        names = {"mysql": ("mariadb", "mysql"), "mysqldump": ("mariadb-dump", "mysqldump")}[tool]
        found = next((n for n in names if shutil.which(n)), names[-1])
        return self.prefix + [found] + self.login + list(args)

    def sql(self, statement, database=None):
        args = ["-N", "-B", "-e", statement] + ([database] if database else [])
        done = subprocess.run(self.command("mysql", *args), env=self.env, capture_output=True, text=True)
        if done.returncode:
            raise RestoreError(f"MariaDB: {done.stderr.strip()}")
        return [line.split("\t") for line in done.stdout.splitlines()]

    def feed(self, database, chunks):
        """Send SQL to mysql; its exit status counts."""
        process = subprocess.Popen(self.command("mysql", database), env=self.env, stdin=subprocess.PIPE,
                                   stderr=subprocess.PIPE)
        try:
            for chunk in chunks:
                process.stdin.write(chunk)
            process.stdin.close()
        except BrokenPipeError:
            pass                                    # mysql stopped early: its message and status follow
        message = process.stderr.read().decode()
        if process.wait():
            raise RestoreError(f"loading into {database} failed: {message.strip()}")


def replication_state(root):
    """'none', 'stopped' (this server is a replica, paused) or 'running'."""
    process = subprocess.run(root.command("mysql", "-e", "SHOW SLAVE STATUS\\G"), env=root.env,
                             capture_output=True, text=True)
    if process.returncode:
        raise RestoreError(f"MariaDB: {process.stderr.strip()}")
    if re.search(r"Slave_(IO|SQL)_Running: (Yes|Connecting|Preparing)", process.stdout):
        return "running"
    return "stopped" if "Slave_IO_Running:" in process.stdout else "none"


def save_current(root, database, path):
    """Dump the database about to be replaced, so the restore can be undone."""
    with gzip.open(path + ".partial", "wb", compresslevel=1) as out:
        process = subprocess.Popen(
            root.command("mysqldump", "--single-transaction", "--quick", "--routines", "--triggers", database),
            env=root.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        shutil.copyfileobj(process.stdout, out)
        message = process.stderr.read().decode()
    if process.wait():
        raise RestoreError(f"could not save the current database: {message.strip()}")
    os.replace(path + ".partial", path)


def load(root, database, dump_path):
    root.sql(f"DROP DATABASE IF EXISTS `{database}`; CREATE DATABASE `{database}`"
             " CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    with gzip.open(dump_path) as dump:
        root.feed(database, iter(lambda: dump.read(1 << 20), b""))


NAME = r"(?:`?([^`\s.;]+)`?\.)?`?([^`\s.;]+)`?"      # v, `v`, db.v or `db`.`v`
VIEW_START = re.compile(rf"DROP TABLE IF EXISTS\s+{NAME}\s*;\s*CREATE OR REPLACE VIEW\s+{NAME}\s+AS\s", re.I)


def read_views(ddl, old_database, database):
    """ddlViews.sql made ready for this database: (its text, the view names). Refuses what it cannot read.

    handleBackup.sh writes `v`; production's qikBackup.sh writes v; older hand-made lists write db.v.
    The definitions always name their own database, in backticks, in front of every table.
    """
    names = []

    def rewrite(match):
        dropped_from, dropped, made_in, made = match.groups()
        if dropped != made or {dropped_from, made_in} - {None, old_database}:
            raise RestoreError(f"ddlViews.sql: not a view of {old_database}: {match.group(0).strip()}")
        names.append(made)
        return f"DROP TABLE IF EXISTS `{made}`; CREATE OR REPLACE VIEW `{made}` AS "

    text = VIEW_START.sub(rewrite, ddl)
    if len(names) != len(re.findall(r"CREATE\b[^;]*?\bVIEW\b", ddl, re.I)) or (ddl.strip() and not names):
        raise RestoreError(f"ddlViews.sql holds view statements this script cannot read (it read {len(names)})")
    return text.replace(f"`{old_database}`", f"`{database}`"), sorted(names)


def check(root, database, tables, expected_views):
    """Every table arrived, every view is there, owned by root and answering."""
    query = f"SELECT count(*) FROM information_schema.tables WHERE table_schema='{database}' AND table_type='BASE TABLE'"
    found = int(root.sql(query)[0][0])
    if found != tables:
        raise RestoreError(f"the dump creates {tables} tables, the database has {found}")
    views = root.sql(f"SELECT table_name, definer FROM information_schema.views WHERE table_schema='{database}' ORDER BY 1")
    names = sorted(name for name, _ in views)
    if set(expected_views or []) - set(names):      # more than expected is fine: the dump brings its own
        raise RestoreError(f"views expected {expected_views}, found {names}")
    for name, definer in views:
        if definer != "root@localhost":
            raise RestoreError(f"view {name} belongs to {definer}, not root@localhost")
        root.sql(f"SELECT count(*) FROM `{name}`", database)
    return found, names
