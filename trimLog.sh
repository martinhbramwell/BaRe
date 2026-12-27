#!/usr/bin/env bash
# trimLog.sh [--dry-run] [--keep-* N] — thin this server's BKP folder by the retention rule (BaRe#18).
# The rule and its safety (nothing deleted until every keeper reads through) are in trim_backups.py;
# this keeps the old name and finds BKP from envars.sh. Try --dry-run first: it only lists.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/load_settings.sh" "${SCRIPT_DIR}/envars.sh"
[[ -n "${TARGET_BENCH:-}" ]] || { echo "envars.sh must set TARGET_BENCH" >&2; exit 1; }
[[ -d "${TARGET_BENCH}/BKP" ]] || { echo "No backup folder ${TARGET_BENCH}/BKP" >&2; exit 1; }
exec "${SCRIPT_DIR}/trim_backups.py" "${TARGET_BENCH}/BKP" "$@"
