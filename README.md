# BaRe — backup/restore for ERPNext bench

Single-responsibility companion app: bench backup, restore, and
replication helpers. Lives alongside the bench it operates on at
`~/frappe-bench-*/BaRe/` on the target host.

## Scripts

- `handleBackup.sh "comment"` — full backup into `BKP/<name>.tgz`, views
  carried as `private/files/ddlViews.sql` (read by `site_views.py` with the
  site's own credentials). Checks the archive before writing `BACKUP.txt`
  and `NotesForBackups.txt`; any failure exits 1. V13 and V16.
- `site_views.py` — writes the site's view definitions (run with the bench's
  Python)
- `test_*.py` — run each as `./test_<name>.py`; stub `bench`, no database
- `handleRestore.sh` — restore a bench from a backup bundle
- `install_backup_timer.py <bench user>` — schedules `handleBackup.sh` as a
  systemd timer (hourly, Mon–Fri 08:00–21:00 Guayaquil time); output in
  `journalctl -u bare-backup`; a failure sends a Telegram message via
  `backup_alert.sh` (settings in `/etc/bare/telegram.env`). `--print` only
  shows the units. Replaces `bkup_cron.sh` (#17)
- `installApps.sh` — install ERPNext apps after a restore
- `extractViewsFromMaster.sh`, `ros.sh`, `rSYNC.sh` — replication helpers
- `trimLog.sh` — thin `BKP` by a retention rule (`trim_backups.py`: newest 5
  of the last 10 days, then hourly/daily/weekly/monthly/yearly); nothing is
  deleted until every keeper reads through; `--dry-run` only lists (#18)
- `utils.sh` — shared shell helpers (sourced)
- `load_settings.sh` — loads `envars.sh` safely into scripts that use `set -e` (sourced; #27)
- `envars.sh` — environment variable definitions (sourced). **Not in git**
  (#19): each server links its own settings file here (or copies
  `envars.example.sh`, the tracked template, and fills it in).
- `WHAT_TO_DO_IF_REPLICATION_STOPS{,.sh,.txt}` — operator runbook for
  replication halts

## Architectural placement — bucket 1

BaRe belongs to **bucket 1 (ESACP-platform)** under the three-bucket
architecture decided in [`martinhbramwell/ESACP` issue #358][bucket-decision]:
universal AI-assisted ERP-maintenance infrastructure, not operating-company-
specific business logic.

BaRe keeps its own repo, tracker, and commit cadence; the bucket-1
association is institutional (governance and discovery flow through
the three-bucket framing). Companion bucket-1 surface — pipelines,
Cytoscape control plane, observability, QA verdict layer — lives in
[`martinhbramwell/ESACP`][esacp-repo].

[bucket-decision]: https://github.com/martinhbramwell/ESACP/issues/358
[esacp-repo]: https://github.com/martinhbramwell/ESACP
