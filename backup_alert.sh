#!/usr/bin/env bash
# backup_alert.sh — Telegram message that the scheduled backup failed, with its last log lines (BaRe#17).
# Run by bare-backup-alert.service (as root, to read the journal). A failed send fails this unit as well.
set -euo pipefail
: "${TELEGRAM_BOT_TOKEN:?not set}" "${TELEGRAM_CHAT_ID:?not set}"
text="BaRe backup FAILED on $(hostname) at $(date '+%F %R %Z').
$(journalctl -u bare-backup.service -n 8 --no-pager -o cat)"
curl -fsS -m 20 -o /dev/null "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
  --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" --data-urlencode "text=${text}"
