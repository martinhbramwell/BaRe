#!/usr/bin/env bash
#
# handleRestore.sh [--live] [ARCHIVE]     (--help explains)
#
# Restores a handleBackup.sh archive onto this server's site. This file only loads envars.sh;
# the work is in restore_backup.py. Runs as the bench user, on V13 and V16. BaRe#16.

set -eo pipefail
export CURR_SCRIPT_DIR=$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" && pwd )
source "${CURR_SCRIPT_DIR}/utils.sh"
export ERPNEXT_SITE_URL TARGET_BENCH MYPWD RESTORE_SITE_CONFIG KEEP_SITE_PASSWORD
exec python3 "${CURR_SCRIPT_DIR}/restore_backup.py" "$@"
