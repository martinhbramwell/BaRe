#!/usr/bin/env python3
"""install_backup_timer.py <bench user> [--print | --dest DIR] — BaRe's scheduled backup as systemd units (BaRe#17).

Renders systemd/*.in for this BaRe folder and that user. --print only shows them. Otherwise (as root) writes
them to --dest (default /etc/systemd/system), reloads systemd and enables bare-backup.timer. It replaces
bkup_cron.sh: same window, and a failure is in the journal and starts bare-backup-alert.service.
Before: remove any crontab line that still calls bkup_cron.sh (it is gone, so that line would fail
unseen), and put TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID in /etc/bare/telegram.env (root, 600).
If Telegram itself fails, only `systemctl --failed` and the journal show the failed backup.
Undo: systemctl disable --now bare-backup.timer; delete the three bare-backup* units from --dest;
systemctl daemon-reload; systemctl reset-failed; /etc/bare/telegram.env stays unless removed too.
"""
import argparse
import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def render(user, bare_dir=HERE):
    """{unit file name: text} with @USER@ and @BARE_DIR@ filled in."""
    units = {}
    for path in sorted(glob.glob(os.path.join(HERE, "systemd", "*.in"))):
        with open(path) as f:
            text = f.read()
        units[os.path.basename(path)[:-3]] = text.replace("@USER@", user).replace("@BARE_DIR@", bare_dir)
    return units


def install(units, dest):
    for name, text in units.items():
        with open(os.path.join(dest, name), "w") as f:
            f.write(text)
    for cmd in (["systemctl", "daemon-reload"], ["systemctl", "enable", "--now", "bare-backup.timer"]):
        subprocess.run(cmd, check=True)
    subprocess.run(["systemctl", "list-timers", "bare-backup.timer", "--no-pager"], check=True)


def main(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("user")
    p.add_argument("--print", action="store_true", help="show the units; change nothing")
    p.add_argument("--dest", default="/etc/systemd/system")
    a = p.parse_args(argv)
    units = render(a.user)
    if a.print:
        for name, text in units.items():
            print(f"### {name}\n{text}")
        return 0
    if os.geteuid() != 0:
        sys.exit("Run as root (or use --print).")
    install(units, a.dest)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
