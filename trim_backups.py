#!/usr/bin/env python3
"""trim_backups.py <BKP dir> [--dry-run] [--keep-* N] — thin BaRe's archives by a retention rule (BaRe#18).

The pattern trimLog.sh had: the newest --keep-recent archives of the last --within-days days, and of the
older ones the newest of each of the last --keep-hourly hours, --keep-daily days, --keep-weekly weeks,
--keep-monthly months and --keep-yearly years that hold an archive (-1 = all), as restic's `forget` counts.

Nothing is deleted until every keeper has been read through as a gzip tar: one bad keeper stops the run
with nothing deleted. An archive whose name carries no date (YYYYMMDD_HHMMSS-…) is always kept.
Then NotesForBackups.txt keeps only the lines of the kept archives and BACKUP.txt names the newest.
"""
import argparse
import datetime
import glob
import os
import sys
import tarfile

PERIODS = (("hourly", "%Y%m%d%H"), ("daily", "%Y%m%d"), ("weekly", "%G%V"), ("monthly", "%Y%m"), ("yearly", "%Y"))


def stamp(name):
    """The archive's time from its name, or None when the name carries no date."""
    try:
        return datetime.datetime.strptime(name[:15], "%Y%m%d_%H%M%S")
    except ValueError:
        return None


def choose(names, now, rule):
    """{name: reason} of the archives to keep. Pure: names are file names, rule the parsed options."""
    keep = {n: "undated" for n in names if stamp(n) is None}
    dated = sorted((n for n in names if stamp(n)), key=stamp, reverse=True)
    cutoff = now - datetime.timedelta(days=rule.within_days)
    recent = [n for n in dated if stamp(n) >= cutoff]
    older = [n for n in dated if stamp(n) < cutoff]
    for n in recent[:rule.keep_recent]:
        keep[n] = "recent"
    for period, fmt in PERIODS:
        left, last = getattr(rule, "keep_" + period), None
        for n in older:
            if left == 0:
                break
            key = stamp(n).strftime(fmt)
            if key != last:
                keep.setdefault(n, period)
                last, left = key, left - 1
    return keep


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


def noted(line):
    """The archive a NotesForBackups.txt line is about: 'name.tgz comment' (old lines: 'name.tgz#…')."""
    words = line.split("#")[0].split()
    return words[0] if words else None


def rewrite(bkp, kept):
    """NotesForBackups.txt without the deleted archives' lines; BACKUP.txt = the newest kept archive."""
    notes = os.path.join(bkp, "NotesForBackups.txt")
    if os.path.exists(notes):
        with open(notes) as f:
            lines = [ln for ln in f if noted(ln) in kept]
        with open(notes + ".tmp", "w") as f:
            f.writelines(lines)
        os.replace(notes + ".tmp", notes)
    newest = max((n for n in kept if stamp(n)), key=stamp, default=None)
    if newest:
        with open(os.path.join(bkp, "BACKUP.txt.tmp"), "w") as f:
            f.write(newest + "\n")
        os.replace(os.path.join(bkp, "BACKUP.txt.tmp"), os.path.join(bkp, "BACKUP.txt"))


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
    if bad:
        for n, why in bad:
            print(f"UNREADABLE keeper {n}: {why}", file=sys.stderr)
        print("Nothing deleted.", file=sys.stderr)
        return 1
    for n in drop:
        os.remove(os.path.join(bkp, n))
    rewrite(bkp, set(keep))
    print(f"Deleted {len(drop)}; every keeper checked.")
    return 0


def parse(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("bkp")
    p.add_argument("--dry-run", action="store_true", help="say what would go; delete nothing")
    p.add_argument("--within-days", type=int, default=10)
    p.add_argument("--keep-recent", type=int, default=5)
    for period, n in zip((x for x, _ in PERIODS), (24, 7, 5, 12, -1)):
        p.add_argument(f"--keep-{period}", type=int, default=n)
    return p.parse_args(argv)


if __name__ == "__main__":
    args = parse(sys.argv[1:])
    sys.exit(run(args.bkp, args, datetime.datetime.now()))
