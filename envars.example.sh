#!/usr/bin/env bash
#
# BaRe environment variables: the EXAMPLE. BaRe reads envars.sh, which git
# ignores (#19): BaRe is a public repository and a filled-in envars.sh holds
# a server's secrets.
#
# On each server, master or replica, keep the real settings file outside the
# repository and link it:   ln -s /path/to/that/servers/envars.sh envars.sh
# or copy this file to envars.sh and fill it in. See utils.sh's loading.
#
# Other BaRe scripts (installApps.sh, ros.sh, rSYNC.sh, trimLog.sh)
# reference additional variables not declared here — extend as their own
# usage gates require.

# Restore-behaviour flags (safe defaults).
export RESTORE_SITE_CONFIG="no"
export KEEP_SITE_PASSWORD="yes"

# Optional API keys for /private/files/apikey.sh recreation post-restore.
# handleRestore.sh guards reads with ${KEYS:-}, so an empty default is fine.
export KEYS=""

# Site/bench/db identity. Deployer MUST populate before handleRestore.sh runs;
# missing values will fail loudly inside handleRestore.sh.
export ERPNEXT_SITE_URL=""
export TARGET_BENCH=""
export MYPWD=""
