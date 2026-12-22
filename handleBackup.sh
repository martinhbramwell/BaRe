#!/usr/bin/env bash
#
# handleBackup.sh "Obligatory comment"
#
# Full backup of this server's site into ${TARGET_BENCH}/BKP/<name>.tgz, in the
# layout handleRestore.sh reads: ./<name>-database.sql.gz, -files.tar,
# -private-files.tar, -site_config_backup.json.
#
# The views travel inside the private files, as private/files/ddlViews.sql
# (the way ce_sri's qikBackup.sh did it), and the ERPNext version as
# private/files/erpnextVersion.txt.
#
# BACKUP.txt and NotesForBackups.txt are written only after the archive has
# been read back and checked. Any failure exits 1 and leaves both untouched.
# Runs as the bench user; needs no root and no ~/.my.cnf. V13 and V16.
# BaRe#13, BaRe#15.

set -eo pipefail

export CURR_SCRIPT_DIR=$( cd -- "$( dirname -- "${BASH_SOURCE[0]}" )" && pwd )
export SCRIPT_NAME=$( basename "${0#-}" )

fail() {
  echo -e "${pRED}Backup FAILED: ${1}${pDFLT}" >&2
  exit 1
}

write_site_extras() {
  local site_dir="${1}" files="${1}/private/files"
  echo -e " - Saving the view definitions to '${files}/ddlViews.sql'"
  VIEWS_WRITTEN=$("${BENCH_PYTHON}" "${CURR_SCRIPT_DIR}/site_views.py" dump "${site_dir}" "${files}/ddlViews.sql") \
    || fail "could not read the views"
  echo -e "   ${VIEWS_WRITTEN} views"
  local version
  version=$(bench version | grep '^erpnext ') || fail "'bench version' names no erpnext"
  echo "${version}" > "${files}/erpnextVersion.txt"
  echo -e " - ERPNext version: ${version}"
}

run_bench_backup() {
  local work="${1}"
  echo -e " - bench --site ${TARGET_HOST} backup --with-files --backup-path ${work}"
  bench --site "${TARGET_HOST}" backup --with-files --backup-path "${work}" > "${work}.log" 2>&1 \
    || { cat "${work}.log" >&2; fail "bench backup failed"; }
  local dbs=( "${work}"/*-database.sql.gz )
  [[ ${#dbs[@]} -eq 1 && -f "${dbs[0]}" ]] || fail "expected one database file in ${work}"
  BACKUP_FILE_UID=$( basename "${dbs[0]}" -database.sql.gz )
  local part
  for part in -files.tar -private-files.tar -site_config_backup.json; do
    [[ -s "${work}/${BACKUP_FILE_UID}${part}" ]] || fail "bench backup wrote no ${BACKUP_FILE_UID}${part}"
  done
}

check_archive() {
  local archive="${1}" uid="${2}" listing views_in_archive
  listing=$(tar -tzf "${archive}") || fail "the archive does not read back"
  [[ $(grep -c "^\./${uid}-" <<< "${listing}") -eq 4 ]] || fail "the archive does not hold the 4 backup files"
  local ddl
  ddl=$(tar -xOzf "${archive}" "./${uid}-private-files.tar" \
    | tar -xOf - --wildcards '*/private/files/ddlViews.sql') \
    || fail "the archive's private files hold no ddlViews.sql"
  # grep -c exits 1 when it counts zero; zero is a valid count, checked below.
  views_in_archive=$(grep -c 'CREATE OR REPLACE VIEW' <<< "${ddl}") || views_in_archive=0
  [[ "${views_in_archive}" -eq "${VIEWS_WRITTEN}" ]] \
    || fail "the archive holds ${views_in_archive} views, the database ${VIEWS_WRITTEN}"
  echo -e " - Checked: 4 files, ${views_in_archive} views"
}

pack() {
  local work="${1}" uid="${2}" archive="${BACKUP_DIR}/${2}.tgz"
  echo -e " - Packing ${archive}"
  ( cd "${work}" && tar -czf "${archive}.partial" ./"${uid}"-* ) || fail "tar failed"
  check_archive "${archive}.partial" "${uid}"
  mv "${archive}.partial" "${archive}"
}

record() {
  local uid="${1}" comment="${2}"
  echo "${uid}.tgz" > "${BACKUP_DIR}/BACKUP.txt"
  echo "${uid}.tgz ${comment}" >> "${BACKUP_DIR}/NotesForBackups.txt"
  echo -e "\n - The 5 most recent backups (${BACKUP_DIR}/NotesForBackups.txt):${pGOLD}"
  tail -n 5 "${BACKUP_DIR}/NotesForBackups.txt"
  echo -ne "${pDFLT}"
}

main() {
  [[ -n "${TARGET_BENCH}" && -n "${TARGET_HOST}" ]] || fail "envars.sh must set TARGET_BENCH and ERPNEXT_SITE_URL"
  BENCH_PYTHON="${TARGET_BENCH}/env/bin/python"
  cd "${TARGET_BENCH}"
  mkdir -p "${BACKUP_DIR}"
  echo -e "\n - Backing up \"${1}\" for site ${TARGET_HOST}"
  write_site_extras "${TARGET_BENCH}/${SITE_PATH}"
  WORK=$(mktemp -d "${BACKUP_DIR}/.work.XXXXXX")
  trap 'rm -rf "${WORK}" "${WORK}.log" "${BACKUP_DIR}"/*.tgz.partial' EXIT
  run_bench_backup "${WORK}"
  pack "${WORK}" "${BACKUP_FILE_UID}"
  record "${BACKUP_FILE_UID}" "${1}"
  echo -e "\n${pGREEN}Backup completed in $(secs_to_human $(( $(date +%s) - start ))): ${BACKUP_DIR}/${BACKUP_FILE_UID}.tgz${pDFLT}\n"
}

[[ -n "${1}" ]] || { echo "Usage:  ${SCRIPT_NAME} \"Obligatory comment in double quotes\"" >&2; exit 1; }
# Sourced at top level, not inside main, so its settings stay global for the EXIT trap.
source "${CURR_SCRIPT_DIR}/utils.sh"
main "$@"
