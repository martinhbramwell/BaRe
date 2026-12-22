# What each BaRe file does for the operator

Issue #12. This file holds no verdicts. Each entry says what the file does on production, read in full from the production copy (`PRODUCTION_20260404/BaRe`, April 2026) and from the runbook that uses it. Entries marked **Q** are questions only the operator can answer. Verdicts come after the operator has corrected this list.

Where the GitHub copy differs from production, the difference is noted. The GitHub changes were made in the ESACP lab in March and April 2026.

## The job BaRe exists for

The runbook `WHAT_TO_DO_IF_REPLICATION_STOPS.sh` brings the replica (formerly iriblu) back into step with production (erpls) after replication stops:

1. Stop ERPNext on both servers. From here on nothing writes to erpls, so the position read in step 6 is exactly where the backup ends.
2. Take a full backup on erpls with ce_sri's `qikBackup.sh` (not BaRe's `handleBackup.sh`).
3. Copy the archive and its two pointer files to the replica's `BKP` folder.
4. Stop replication on the replica.
5. Restore the archive on the replica with BaRe's `handleRestore.sh`.
6. Read the master's binlog file and position.
7. Point the replica at them and start replication.
8. Raise the watchdog counter on erpls.
9. Read the counter on the replica, which proves changes arrive.
10. Restart ERPNext on erpls only. "Do NOT restart ERPNext on slave."

The views travel inside the backup: `qikBackup.sh` first writes their definitions to `private/files/ddlViews.sql`, so the file is in the private-files archive. `handleRestore.sh` then re-applies it after `bench restore`. senh holds a copy of that file dated 2026-01-12, which is likely the last time `qikBackup.sh` ran on erpls.

## Per file

**`handleRestore.sh`**: restores the archive named in `BKP/BACKUP.txt` onto this server's site. Steps:

- **Rename:** if the archive comes from a site with another name (erpls onto iriblu), it renames the archive's files and the site name inside the archive's `site_config.json` to this site's, then repacks it and points `BACKUP.txt` at the new archive.
- **Site config:** `RESTORE_SITE_CONFIG` decides whether the archive's `site_config.json` replaces this site's, after a dated safety copy is made. `KEEP_SITE_PASSWORD` keeps this server's database password, or sets the archive's password on the database user.
- **Restore:** `bench restore` of the database, public files and private files, using MariaDB root's password (`MYPWD`).
- **Views:** re-applies `ddlViews.sql` from the restored private files, as root.
- **Restart:** switched off on production (`1 == 0`), in line with step 10 of the runbook. **GitHub switched it on.**
- **Google sign-in:** switched on. Through the site's API, using `apikey.sh` from the private files, it deletes the `google` Social Login Key and inserts the one in `sites/<site>/socials_google.json`. This server's own Google sign-in replaces production's.

The `if [[ 1 == … ]]` lines are the operator's switches for these stages.

GitHub adds:

- the ESACP lab's fixers from `/tmp/vm_scripts`, then `bench migrate`;
- clearing the Social Login keys;
- `curl --insecure`;
- the database name rewritten inside the views;
- stopping on a failed views step.

- **Q1.** What is `ERPNEXT_SITE_URL` on the replica: its own name, or production's? `restoreSocialLoginConfig` calls `https://<that name>/api`. With ERPNext stopped on the replica, the call can only work if that name points to a server that is running.
- **Q2.** Is `ProdBckup.txt` meant to keep the name of the last production archive after a restore has pointed `BACKUP.txt` at a renamed copy?

**`handleBackup.sh`**: BaRe's own on-demand backup, with an obligatory comment.

- Writes the ERPNext version to `private/files/erpnextVersion.txt`, so the version travels with the backup.
- Runs `bench backup --with-files`.
- Saves the view definitions as `<backup>-views.ddl` beside the backup files, so they are in the archive but not where the restore looks for them.
- Packs everything into `BKP/<backup>.tgz`, removes the loose files, points `ProdBckup.txt` and `BACKUP.txt` at the archive, and adds `<archive> <comment>` to `NotesForBackups.txt`.

It matches production exactly. On V16 it makes no archive (#13: V16 prints absolute paths).

- **Q3.** Is `handleBackup.sh` the scheduled one (through `bkup_cron.sh`), while `qikBackup.sh` is the one you run by hand before a re-seed? They differ in where the views go and in the format of the `NotesForBackups.txt` line (`<archive> <comment>` against `<comment> :: <archive>`).

**`bkup_cron.sh`**: meant to be called from cron with the argument `RunFromCron`.

- Runs `handleBackup.sh` with a dated comment, but only between 08:00 and 21:59 Guayaquil time, Monday to Friday. Otherwise it records why it skipped.
- `createTestRecords` (unused) replays a date range to test that schedule.

Production also holds `bkup_cron (copy 1).sh`, an earlier version that sources `trimLog.sh` and starts the window at 07:00.

- **Q4.** Does erpls's crontab run `bkup_cron.sh`, and how often? Neither erp2 nor senh has a crontab for `admin` or root.

**`trimLog.sh`**: thins the `BKP` folder by the list in `NotesForBackups.txt`.

- Keeps up to 5 backups from the last 10 days.
- Before that, keeps one backup per year, month, week, day and hour boundary.
- It copies the keepers to `/dev/shm`, empties `BKP` of `20*.tgz`, copies the keepers back, rewrites `NotesForBackups.txt` and points `BACKUP.txt` at the newest.
- An abort trap and `set -e` stop it at the first error, before the delete when an earlier step fails.

- **Q5.** Is it run by hand, by cron, or through `bkup_cron (copy 1).sh`?

**`utils.sh`** (sourced): the timer, the colours, the folder names, and the loading of `envars.sh`.

On production, `envars.sh` must be a symlink; this suggests that one settings file is shared by several tools (ce_sri's `qikBackup.sh` reads `/opt/ce_sri/envars.sh`). GitHub also accepts a plain file (#6), and uses `/tmp` instead of `/dev/shm`, which was too small for the lab's archives.

- **Q6.** Is BaRe's `envars.sh` on erpls a symlink to `/opt/ce_sri/envars.sh`?

**`envars.sh`**: on production, the server's whole settings file (about 55 values: site, bench, certificates, SRI, Telegram, keys). BaRe uses six of them. GitHub ships the six as blanks.

**`extractViewsFromMaster.sh`**: on the master, writes `CREATE OR REPLACE VIEW` statements for production's database (its name is written into the script) to `/tmp/views_export.sql`, through MariaDB's `INTO OUTFILE`.

- **Q7.** Was this how `ddlViews.sql` was made before `qikBackup.sh` did it, or does it serve another purpose (the Sheets data pump that reads the views)?

**`ros.sh`**: "run on save". Runs a command once, then again each time a file changes under a folder (`inotifywait`). It installs `inotify-tools` and `tree` if they are missing. A development aid; you use it a lot.

**`rSYNC.sh`**: watches the folder it is started in and copies every change to `BaRe/` on the server named in `envars.sh` (`SERVER`, `ERP_USER_NAME`, `TARGET_BENCH_NAME`). It does not copy `envars.sh`. It is the development loop for editing BaRe on a workstation.

**`WHAT_TO_DO_IF_REPLICATION_STOPS.sh`**: the runbook above. Its first two lines stop it from being run as a script. The symlink without the extension points to it.

**`WHAT_TO_DO_IF_REPLICATION_STOPS.txt`**: an earlier version. It has no watchdog check, and it restarts ERPNext on master and slave alike. The `.sh` restarts the master only.

- **Q8.** May the `.txt` go, since the `.sh` supersedes it?

**`misc/50-server.cnf`**: MariaDB 10.6's packaged server config, identical except for one line: `collation-server = utf8mb4_unicode_ci` instead of `utf8mb4_general_ci`, which is the collation Frappe expects. It is the reference config for setting up a server.

**`installApps.sh`** (GitHub only, written in the ESACP lab, March 2026): prepares the lab bench `frappe-bench-T1LAB` for a production restore.

- Installs `ce_sri`, `returnable` and `route_planner` into the bench's Python and adds them to `apps.txt`.
- Runs `bench migrate`.
- Places `ddlViews.sql` from `ce_sri`.

ESACP's paused lab pipeline calls it. It was never on production.

**`README.md`, `.gitignore`** (GitHub only): description and the bucket note. `.gitignore` leaves out `BKP/`, `*.log` and `misc/`. `misc/50-server.cnf` is in git all the same, because it was added before that rule. `envars.sh` is not ignored, so a filled-in copy could be committed by mistake.

## Answers and proposals (2026-12-21)

The operator answered Q1 to Q8, and asked for a proposal where the answer was "which is more sensible?" or "is there a better way?". These are proposals, not verdicts: the operator confirms them first.

- **Q1, answered from the code.** `handleRestore.sh` renames every erpls reference to the replica's own name, so `ERPNEXT_SITE_URL` on the replica is the replica's name. `restoreSocialLoginConfig` therefore calls the replica itself. During the runbook ERPNext is stopped there (the restart before it is switched off with `1 == 0`), so the call cannot succeed, and the script prints "API call to get name of company failed". That is harmless. The step only matters when a copy is to become a live site (a failover, or a test copy). **Proposal:** run it only in a restore that makes a live site, never in the replica re-seed.
- **Q2.** Nothing reads `ProdBckup.txt`. `handleBackup.sh` and `qikBackup.sh` write it and copy it to `BACKUP.txt`; no script reads it back. This fits the operator's memory: a saved name, so that `cp ProdBckup.txt BACKUP.txt` resets the pointer by hand. **Proposal:** drop it; `bklst` lists the archives and `rstr` takes a name.
- **Q3.** `qikBackup.sh` is the more sensible one, and it is the one `handleRestore.sh` matches. It writes the views to `private/files/ddlViews.sql`, which goes inside the private-files archive, and `handleRestore.sh` re-applies exactly that file. `handleBackup.sh` writes `<archive>-views.ddl` beside the database file, and no restore reads it. Restoring a `handleBackup.sh` archive re-applies whatever `ddlViews.sql` the last `qikBackup.sh` left in the private files, which may be old. **Proposal:** one backup command, in BaRe (backup is BaRe's job, not ce_sri's), carrying the views the `qikBackup.sh` way. A scheduled run and a manual run differ only in the comment.
- **Q4.** `bkup_cron.sh` is meant to run every hour from cron. It backs up only Monday to Friday, 08:00 to 21:00 Guayaquil time, and throws away all output (`&>/dev/null`). Its purpose holds up: the replica copies a mistaken delete within a second, so only a backup taken during working hours restores the row as it was before the mistake. **Proposal:** keep that purpose. Put the time window in the schedule itself (a systemd timer, `OnCalendar=Mon..Fri 08..21:00 America/Guayaquil`) instead of in shell. Report failures instead of discarding output; the V16 failure in #13 was silent for exactly that reason.
- **Q5.** It looks like that: `trimLog.sh` prints as it goes and takes no "from cron" argument, so it is a manual tool. It keeps the newest five archives of the last ten days, thins older ones to about one per hour, day, week, month and year, and deletes the rest. One risk: it first copies the keepers to `/dev/shm` (RAM) with a generated script, then deletes every `20*.tgz` in `BKP`. The generated script's exit status is that of its last `cp` only, so a keeper whose copy failed (RAM full, for instance) is deleted anyway. **Proposal:** a retention rule (`--keep-hourly/daily/weekly/monthly/yearly`) that deletes nothing until the keepers are checked. restic's `forget` already does this nightly on senh.
- **Q6, answered from the code.** `utils.sh` refuses to run unless `envars.sh` is a symlink, so on production it always was one. What makes sense: the real file lives outside the repository, one per server (master or replica), and BaRe holds only the symlink to it. **Proposal:** stop tracking `envars.sh`; ship `envars.example.sh` and add `envars.sh` to `.gitignore`. BaRe is a public repository, so this matters. Its git history holds no filled-in values.
- **Q7.** Nothing references `extractViewsFromMaster.sh`: no script in production's BaRe or ce_sri, and nothing in LSKB or ESACP. **Proposal:** drop it; the backup command carries the views.
- **Q8.** The extension-less `WHAT_TO_DO_IF_REPLICATION_STOPS` is a symlink to the `.sh` (the production snapshot holds it as a copy). The `.txt` is the older version that restarts ERPNext on the replica, which is the act that broke replication from Dec 6 to 10. **Proposal:** delete both; git history keeps them. Keep the `.sh` name, because LSKB's `operator_home` role copies it to `~` and the `chkrep` message points to it.
