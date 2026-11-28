#!/usr/bin/env bash
# Remove the unzipped work files (<data dir>/work/). Takes the data-directory lock, so it
# never removes files that a running load is reading.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
lock_data_dir
[[ "${WORK_DIR:?}" == */work ]] || die "unexpected work directory: $WORK_DIR"
rm -rf -- "$WORK_DIR"
log "removed $WORK_DIR"
