#!/usr/bin/env bash
# source load_settings.sh FILE — load a server's settings file (envars.sh) into a script that uses `set -e` or `set -u`.
#
# Settings files were written for shells without them: `read -r -d '' NAME <<EOTH`, used on the V13
# servers, returns 1 although it worked, and `set -e` then ended the script without a word (BaRe#27).
# So both are suspended while the file loads, and put back afterwards. Syntax errors still stop the script,
# and each script checks the settings it needs. Not a function: the file's `declare`s must stay global.
if ! bash -n "${1}"; then
  echo "The settings file '${1}' cannot be loaded (see above). Cannot proceed." >&2
  exit 1
fi
SHELL_FLAGS_BEFORE_SETTINGS=$-
set +eu
source "${1}"
if [[ ${SHELL_FLAGS_BEFORE_SETTINGS} == *u* ]]; then set -u; fi
if [[ ${SHELL_FLAGS_BEFORE_SETTINGS} == *e* ]]; then set -e; fi
