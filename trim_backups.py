#!/usr/bin/env python3
"""trim_backups.py <BKP dir> [--dry-run] [--keep-* N] — thin BaRe's archives by a retention rule (BaRe#18).

The rule is in trim_rule.py. Nothing is deleted until every keeper has been read through as a gzip tar:
one bad keeper stops the run with nothing deleted. Then NotesForBackups.txt keeps only the lines of the
kept archives and BACKUP.txt names the newest.
"""
import datetime
import glob
import os
import sys
import tarfile

from trim_rule import choose, noted, parse, stamp


def unreadable(path):
    """None when the archive reads through as a gzip tar, else why not."""
    try:
        with tarfile.open(path, "r:gz") as t:
            for member in t:
                if member.isfile():
                    t.extractfile(member).read()
        return None
    except (OSError, tarfile.TarError, EOFError) as e:
        return f"{type(e).__name__}: {e}"


def replace_file(path, text):
    with open(path + ".tmp", "w") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def rewrite(bkp, kept):
    """NotesForBackups.txt without the deleted archives' lines; BACKUP.txt = the newest kept archive."""
    notes = os.path.join(bkp, "NotesForBackups.txt")
    if os.path.exists(notes):
        with open(notes) as f:
            replace_file(notes, "".join(ln for ln in f if noted(ln) in kept))
    newest = max((n for n in kept if stamp(n)), key=stamp, default=None)
    if newest:
        replace_file(os.path.join(bkp, "BACKUP.txt"), newest + "\n")


def run(bkp, rule, now):
    names = sorted(os.path.basename(p) for p in glob.glob(os.path.join(bkp, "20*.tgz")))
    keep = choose(names, now, rule)
    drop = [n for n in names if n not in keep]
    for n in names:
        print(f"{'keep' if n in keep else 'DROP'}  {n}  {keep.get(n, '')}")
    print(f"{len(keep)} kept, {len(drop)} to delete")
    if rule.dry_run:
        return 0
    bad = [(n, why) for n in sorted(keep) if (why := unreadable(os.path.join(bkp, n)))]
    for n, why in bad:
        print(f"UNREADABLE keeper {n}: {why}", file=sys.stderr)
    if bad:
        print("Nothing deleted.", file=sys.stderr)
        return 1
    for n in drop:
        os.remove(os.path.join(bkp, n))
    rewrite(bkp, set(keep))
    print(f"Deleted {len(drop)}; every keeper checked.")
    return 0


if __name__ == "__main__":
    args = parse(sys.argv[1:])
    sys.exit(run(args.bkp, args, datetime.datetime.now()))
