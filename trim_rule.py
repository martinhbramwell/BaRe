"""The retention rule of trim_backups.py (BaRe#18): pure, no file access; tested in test_trim_backups.py.

The pattern trimLog.sh had: the newest --keep-recent archives of the last --within-days days, and of the
older ones the newest of each of the last --keep-hourly hours, --keep-daily days, --keep-weekly weeks,
--keep-monthly months and --keep-yearly years that hold an archive (-1 = all), as restic's `forget` counts.
An archive whose name carries no date (YYYYMMDD_HHMMSS-…) is always kept.
"""
import argparse
import datetime

PERIODS = (("hourly", "%Y%m%d%H"), ("daily", "%Y%m%d"), ("weekly", "%G%V"), ("monthly", "%Y%m"), ("yearly", "%Y"))


def stamp(name):
    """The archive's time from its name, or None when the name carries no date."""
    try:
        return datetime.datetime.strptime(name[:15], "%Y%m%d_%H%M%S")
    except ValueError:
        return None


def choose(names, now, rule):
    """{name: reason} of the archives to keep; names are file names, rule the parsed options."""
    keep = {n: "undated" for n in names if stamp(n) is None}
    dated = sorted((n for n in names if stamp(n)), key=stamp, reverse=True)
    cutoff = now - datetime.timedelta(days=rule.within_days)
    for n in [n for n in dated if stamp(n) >= cutoff][:rule.keep_recent]:
        keep[n] = "recent"
    older = [n for n in dated if stamp(n) < cutoff]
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


def noted(line):
    """The archive a NotesForBackups.txt line is about: 'name.tgz comment' (old lines: 'name.tgz#…')."""
    words = line.split("#")[0].split()
    return words[0] if words else None


def parse(argv):
    p = argparse.ArgumentParser(description="Thin BaRe's BKP folder by a retention rule (BaRe#18).")
    p.add_argument("bkp")
    p.add_argument("--dry-run", action="store_true", help="say what would go; delete nothing")
    p.add_argument("--within-days", type=int, default=10)
    p.add_argument("--keep-recent", type=int, default=5)
    for (period, _), n in zip(PERIODS, (24, 7, 5, 12, -1)):
        p.add_argument(f"--keep-{period}", type=int, default=n)
    a = p.parse_args(argv)
    if a.within_days < 0 or a.keep_recent < 0:   # a negative slice would drop the newest archive
        p.error("--within-days and --keep-recent must be 0 or more")
    return a
