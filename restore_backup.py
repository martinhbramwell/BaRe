#!/usr/bin/env python3
"""Restore a BaRe archive onto this server's site (BaRe#16). Called by handleRestore.sh, which loads envars.sh.

    handleRestore.sh [ARCHIVE]          the replica re-seed: ERPNext and replication must be stopped, and ERPNext
                                        STAYS stopped (a replica that runs it diverges from production)
    handleRestore.sh --live [ARCHIVE]   a working site: stops ERPNext, restores, migrates, starts it again,
                                        then puts back this server's own Google sign-in

ARCHIVE is a name in BKP or a full path; without it, the one BACKUP.txt names. Nothing is touched until the
archive has been read and checked and the site's name typed. The database being replaced is saved in BKP first.
Any failure exits 1.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime

import restore_archive as archive_side
import restore_database as database_side
from restore_archive import RestoreError


def say(text):
    print(f" - {text}", flush=True)


def run(*command, cwd=None):
    say(" ".join(command))
    if subprocess.run(command, cwd=cwd).returncode:
        raise RestoreError(f"failed: {' '.join(command)}")


class Site:
    def __init__(self, env):
        self.bench, self.name = env.get("TARGET_BENCH", "").rstrip("/"), env.get("ERPNEXT_SITE_URL", "")
        self.dir = os.path.join(self.bench, "sites", self.name)
        self.config_path = os.path.join(self.dir, "site_config.json")
        self.backups = os.path.join(self.bench, "BKP")
        if not (self.bench and self.name and os.path.isfile(self.config_path)):
            raise RestoreError("envars.sh must set TARGET_BENCH and ERPNEXT_SITE_URL to a site that exists here")
        with open(self.config_path) as f:
            self.config = json.load(f)
        self.database = self.config["db_name"]

    def groups(self):
        bench = os.path.basename(self.bench)
        return [f"{bench}-web:", f"{bench}-workers:"]

    def erpnext_runs(self):
        listing = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True, check=True).stdout
        return any(self.bench + "/" in line and re.search(r"gunicorn|bench_helper", line)
                   for line in listing.splitlines())

    def major_version(self):
        with open(os.path.join(self.bench, "apps", "erpnext", "erpnext", "__init__.py")) as f:
            return re.search(r"__version__\s*=\s*['\"](\d+)", f.read()).group(1)


def check_version(site, private_tar):
    """A V13 archive on a V16 server is a migration, not a restore, and would arrive with live mail and SRI settings."""
    text = archive_side.read_private(private_tar, "erpnextVersion.txt")
    found = re.search(r"erpnext (\d+)", text or "")
    if not found:
        say("the archive does not say which ERPNext version made it")
        return
    if found.group(1) != site.major_version():
        raise RestoreError(f"the archive is from ERPNext V{found.group(1)}, this server runs V{site.major_version()}")


def inspect(site, wanted, work):
    """Everything that can be checked while the site is still untouched."""
    path = archive_side.choose(site.backups, wanted)
    say(f"checking {path}")
    parts, uid = archive_side.unpack(path, work)
    files = [archive_side.check_files(parts[part], kind)
             for part, kind in (("-files.tar", "public"), ("-private-files.tar", "private"))]
    check_version(site, parts["-private-files.tar"])
    with open(parts["-site_config_backup.json"]) as f:
        archived = json.load(f)
    tables = archive_side.check_dump(parts["-database.sql.gz"])
    ddl, views = archive_side.read_private(parts["-private-files.tar"], "ddlViews.sql"), None
    if ddl is not None:
        ddl, views = database_side.read_views(ddl, archived["db_name"], site.database)
    say(f"complete: {tables} tables, {'no list of' if views is None else len(views)} views,"
        f" {files[0]} public and {files[1]} private files")
    return {"path": path, "parts": parts, "site_alias": uid.split("-", 1)[1], "config": archived,
            "tables": tables, "ddl": ddl, "views": views}


def confirm(site, found, live):
    print(f"\nThis REPLACES the database and files of {site.name} with {os.path.basename(found['path'])}.\n"
          f"Afterwards ERPNext will be {'RUNNING' if live else 'left STOPPED'}.\nType {site.name} to go on: ", end="", flush=True)
    if sys.stdin.readline().strip() != site.name:
        raise RestoreError("not confirmed; nothing was changed")


def restore_config(site, found, env):
    if env.get("RESTORE_SITE_CONFIG") != "yes":
        say("site_config.json kept (RESTORE_SITE_CONFIG is not yes)")
        if found["config"].get("encryption_key") not in (None, site.config.get("encryption_key")):
            say("NOTE: the archive has another encryption key: passwords saved inside ERPNext will not open")
        return None
    old = found["site_alias"].replace("_", ".")
    keep = env.get("KEEP_SITE_PASSWORD") != "no"
    merged = archive_side.merged_config(found["config"], site.config, old if old != site.name else "", site.name, keep)
    say(f"site_config.json replaced; the old one is {archive_side.write_config(site.config_path, merged)}")
    return None if keep else merged["db_password"]


def set_password(root, user, password):
    quoted = password.replace("\\", "\\\\").replace("'", "\\'")
    hosts = root.sql(f"SELECT host FROM mysql.user WHERE user='{user}'")
    if not hosts:
        raise RestoreError(f"MariaDB has no user {user} to give the archive's password to")
    for (host,) in hosts:           # sent as input, not on the command line, where `ps` and sudo's log show it
        root.feed("mysql", [f"ALTER USER '{user}'@'{host}' IDENTIFIED BY '{quoted}';".encode()])


def replace_everything(site, found, root, env):
    saved = os.path.join(site.backups, f"before-restore-{datetime.now():%Y%m%d_%H%M%S}.sql.gz")
    database_side.save_current(root, site.database, saved)
    say(f"the database being replaced is saved: {saved}")
    try:
        database_side.load(root, site.database, found["parts"]["-database.sql.gz"])
        if found["views"]:
            root.feed(site.database, [found["ddl"].encode()])
        tables, views = database_side.check(root, site.database, found["tables"], found["views"])
        say(f"database restored and checked: {tables} tables, {len(views)} views, each view answers")
        for part, kind in (("-files.tar", "public"), ("-private-files.tar", "private")):
            say(f"{kind} files put back: {archive_side.put_files_back(found['parts'][part], kind, site.dir)}")
        password = restore_config(site, found, env)
        if password:
            set_password(root, site.config.get("db_user") or site.database, password)
    except (RestoreError, OSError, tarfile.TarError) as error:
        raise RestoreError(f"{error}\n   THE SITE IS NOT USABLE NOW. Its old database is in {saved}")
    return saved


def stop_erpnext(site):
    run("sudo", "supervisorctl", "stop", *site.groups())
    if site.erpnext_runs():
        raise RestoreError("ERPNext still runs after supervisorctl stop; the database was not touched")


def make_live(site):
    run("bench", "--site", site.name, "migrate", cwd=site.bench)
    run("bench", "--site", site.name, "clear-cache", cwd=site.bench)
    run("sudo", "supervisorctl", "start", *site.groups())
    settings = os.path.join(site.dir, "socials_google.json")
    if os.path.isfile(settings):
        run(os.path.join(site.bench, "env", "bin", "python"),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "restore_google_sign_in.py"), site.name, settings,
            cwd=os.path.join(site.bench, "sites"))
    else:
        say(f"Google sign-in left as the archive has it (no {settings})")


def restore(args, env, work_root=None):
    site = Site(env)
    for stale in glob.glob(os.path.join(site.backups, ".restore.*")):
        say(f"left over from an earlier restore: {stale}")
    root = database_side.Root(env.get("MYPWD"))
    with tempfile.TemporaryDirectory(prefix=".restore.", dir=work_root or site.backups) as work:
        found = inspect(site, args.archive, work)
        replication = database_side.replication_state(root)
        if replication == "running":
            raise RestoreError("replication is running into this database: STOP SLAVE first")
        if args.live and replication != "none":
            raise RestoreError("this server is a replica: ERPNext must stay off here, so --live is refused")
        if not args.live and site.erpnext_runs():
            raise RestoreError("ERPNext is running: stop it first (or use --live for a working site)")
        confirm(site, found, args.live)
        if args.live:
            stop_erpnext(site)
        saved = replace_everything(site, found, root, env)
        if args.live:
            try:
                make_live(site)
            except RestoreError as error:
                raise RestoreError(f"{error}\n   The archive is restored, but ERPNext was not brought up."
                                   f" The old database is in {saved}")
    print("\nRestore completed. " + ("ERPNext is running." if args.live else "ERPNext is still stopped."))


def main():
    parser = argparse.ArgumentParser(prog="handleRestore.sh", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("archive", nargs="?")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    try:
        restore(args, os.environ)
    except (RestoreError, OSError) as error:
        print(f"\nRestore FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
