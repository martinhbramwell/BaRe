#!/usr/bin/env python3
"""The backup archive's side of a restore (BaRe#16): open it, check it, put its files back.

An archive holds 4 files, <date>-<site with _ for .>-{database.sql.gz,files.tar,private-files.tar,
site_config_backup.json}. Everything here that can fail is meant to run BEFORE the database is touched.
"""
import gzip
import json
import os
import re
import shutil
import tarfile
from datetime import datetime

PARTS = ("-database.sql.gz", "-files.tar", "-private-files.tar", "-site_config_backup.json")
DATABASE_KEYS = ("db_name", "db_password", "db_user", "db_host", "db_port", "db_type", "db_socket")


class RestoreError(Exception):
    """A reason to stop, in words for the operator."""


def choose(backup_dir, wanted):
    """The archive to restore: the one named, else the one BACKUP.txt names."""
    if not wanted:
        pointer = os.path.join(backup_dir, "BACKUP.txt")
        if not os.path.isfile(pointer):
            raise RestoreError(f"no archive named, and there is no {pointer}")
        with open(pointer) as f:
            wanted = f.read().strip()
    path = wanted if os.path.isabs(wanted) else os.path.join(backup_dir, wanted)
    if not wanted or not os.path.isfile(path):
        raise RestoreError(f"archive not found: {path}")
    return path


def unpack(archive, work):
    """Unpack the 4 files into work; returns {part: path} and the archive's '<date>-<site>' name."""
    try:
        with tarfile.open(archive) as tar:
            files = [m for m in tar.getmembers() if m.isfile()]
            for member in files:
                member.name = os.path.basename(member.name)
                tar.extract(member, work)
    except (tarfile.TarError, EOFError, OSError) as error:
        raise RestoreError(f"the archive does not read: {error}")
    databases = [m.name for m in files if m.name.endswith(PARTS[0])]
    if len(databases) != 1:
        raise RestoreError(f"expected one database file in the archive, found {len(databases)}")
    uid = databases[0][:-len(PARTS[0])]
    found = {part: os.path.join(work, uid + part) for part in PARTS}
    missing = [part for part, path in found.items() if not os.path.isfile(path)]
    if missing:
        raise RestoreError(f"the archive lacks {', '.join(missing)}")
    return found, uid


def check_dump(path):
    """Read the whole dump once: it must be complete. Returns how many tables it creates."""
    tables, tail = 0, b""
    try:
        with gzip.open(path) as dump:
            for line in dump:
                if line.startswith(b"CREATE TABLE "):
                    tables += 1
                if line.strip():
                    tail = line
    except (OSError, EOFError) as error:
        raise RestoreError(f"the database file does not read: {error}")
    if not tail.startswith(b"-- Dump completed"):
        raise RestoreError("the database file is incomplete (no 'Dump completed' at its end)")
    if not tables:
        raise RestoreError("the database file creates no tables")
    return tables


def inside(name, kind):
    """'x/<any site>/private/files/a/b' -> 'a/b'. V13 stores site paths, V16 whole bench paths."""
    match = re.search(rf"(?:^|/){kind}/files/(.+)$", name)
    if not match:
        return None
    relative = os.path.normpath(match.group(1))
    if relative.startswith(("..", "/")):
        raise RestoreError(f"the archive holds an unsafe path: {name}")
    return relative


def read_private(path, name):
    """The text of one file at the top of the private files, or None."""
    with tarfile.open(path) as tar:
        for member in tar:
            if member.isfile() and inside(member.name, "private") == name:
                return tar.extractfile(member).read().decode()
    return None


def check_files(path, kind):
    """Read a whole tar of files once. A tar cut between two files reads without an error, so its end is checked too."""
    count = 0
    try:
        with open(path, "rb") as raw:
            raw.seek(-1024, os.SEEK_END)
            if raw.read().strip(b"\0"):
                raise RestoreError(f"the {kind} files are incomplete (their tar has no end mark)")
        with tarfile.open(path) as tar:
            for member in tar:
                if member.isfile() and inside(member.name, kind) is not None:
                    count += 1
                    with tar.extractfile(member) as source:
                        while source.read(1 << 20):
                            pass
    except (tarfile.TarError, EOFError, OSError) as error:
        raise RestoreError(f"the {kind} files do not read: {error}")
    return count


def put_files_back(tar_path, kind, site_dir):
    """Write the archive's files over the site's; files added since are kept. Returns the count."""
    target, count = os.path.join(site_dir, kind, "files"), 0
    with tarfile.open(tar_path) as tar:
        for member in tar:
            relative = inside(member.name, kind) if member.isfile() else None
            if relative is None:
                continue
            path = os.path.join(target, relative)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with tar.extractfile(member) as source, open(path + ".restoring", "wb") as out:
                shutil.copyfileobj(source, out)
            os.utime(path + ".restoring", (member.mtime, member.mtime))
            os.replace(path + ".restoring", path)
            count += 1
    return count


def merged_config(archived, current, old_site, new_site, keep_password):
    """The archive's site config, renamed to this site, on this server's own database."""
    text = json.dumps(archived)
    merged = json.loads(text.replace(old_site, new_site)) if old_site else archived
    for key in DATABASE_KEYS:
        merged.pop(key, None)
        if key in current:
            merged[key] = current[key]
    if not keep_password:
        merged["db_password"] = archived["db_password"]
    return merged


def write_config(path, config):
    """Replace the site config, after a dated safety copy. Returns the copy's name."""
    copy = f"{path[:-5]}_{datetime.now():%Y-%m-%d_%H.%M.%S}.json"
    shutil.copy2(path, copy)
    with open(path + ".new", "w") as f:
        json.dump(config, f, indent=1)
    shutil.copymode(path, path + ".new")
    os.replace(path + ".new", path)
    return copy
