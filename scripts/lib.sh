# Shared helpers for the pipeline scripts. Source it, don't run it.
# shellcheck shell=bash

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Configuration: variables already set in the environment win, then .env (simple
# KEY=VALUE lines, as in .env.example), then defaults.
if [[ -f "$ROOT/.env" ]]; then
    while IFS='=' read -r key value; do
        [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue  # skip comments and blank lines
        value="${value%$'\r'}"; value="${value%\"}"; value="${value#\"}"
        [[ -n "${!key+x}" ]] || export "$key=$value"
    done < "$ROOT/.env"
fi
export PGHOST="${PGHOST:-localhost}" PGPORT="${PGPORT:-5433}" PGDATABASE="${PGDATABASE:-radioref}"
export PGUSER="${PGUSER:-radioref}" PGPASSWORD="${PGPASSWORD:-radioref}"
export PGCONNECT_TIMEOUT="${PGCONNECT_TIMEOUT:-10}"
RADIOREF_DATASET_ID="${RADIOREF_DATASET_ID:-551d4ff3c751df55da0cd89f}"
DATA_DIR="${RADIOREF_DATA_DIR:-data}"
[[ "$DATA_DIR" = /* ]] || DATA_DIR="$ROOT/$DATA_DIR"
ARCHIVE_DIR="$DATA_DIR/archive"
WORK_DIR="$DATA_DIR/work"

# Python: the project venv if it exists, else system python3. The releases module is
# standard-library only, so PYTHONPATH=src is enough (works from cron without the venv).
if [[ -x "$ROOT/.venv/bin/python" ]]; then PYTHON="$ROOT/.venv/bin/python"; else PYTHON="python3"; fi
export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"

# Generic client name: no personal details are sent to data.gouv.fr.
USER_AGENT="radioref-qod/0.1 (public data quality tool)"

# Tables per zip, in load order. File names are upper case: SUP_SUPPORT.txt -> raw.sup_support.
DATA_TABLES=(sup_station sup_support sup_antenne sup_emetteur sup_bande)
REF_TABLES=(sup_nature sup_exploitant sup_proprietaire sup_type_antenne)

log() { printf '%s [%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$(basename "$0")" "$*" >&2; }
die() { log "ERROR: $*"; exit 1; }

psql_q() { psql -X -q -v ON_ERROR_STOP=1 "$@"; }

# Release ids are extract dates. "YYYY-MM-DD" -> "YYYYMMDD" for partition names.
check_release_id() {
    [[ "$1" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || die "release id must be YYYY-MM-DD, got '$1'"
    date -d "$1" >/dev/null 2>&1 || die "invalid date '$1'"
}
compact_id() { echo "${1//-/}"; }

# One fetch or load at a time per data directory: a forced fetch must not replace an
# archive that a load is reading, and two loads must not share a work directory.
lock_data_dir() {
    mkdir -p "$DATA_DIR"
    exec 9>"$DATA_DIR/.lock"
    flock -n 9 || die "another fetch or load is running on $DATA_DIR (lock file $DATA_DIR/.lock)"
}

# Newest archived release whose SHA256SUMS exists (fetch publishes it last), if any.
latest_archived() {
    local d latest=""
    for d in "$ARCHIVE_DIR"/[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]; do  # sorted by the glob
        if [[ -f "$d/SHA256SUMS" ]]; then latest="${d##*/}"; fi
    done
    [[ -n "$latest" ]] && echo "$latest"
}

# Refuse a zip whose directory announces too many entries or too many bytes before it is
# expanded. ANFR zips hold 4-5 files and ~380 MB uncompressed (2026): the limits leave ~10x.
MAX_ZIP_ENTRIES=50
MAX_ZIP_BYTES=$((4 * 1024 * 1024 * 1024))
check_zip_size() {  # path to a zip
    local entries bytes
    read -r entries _ bytes _ < <(unzip -Zt "$1" 2>/dev/null) || die "cannot read the zip directory of $1"
    [[ "$entries" =~ ^[0-9]+$ && "$bytes" =~ ^[0-9]+$ ]] || die "unexpected zip summary for $1"
    (( entries <= MAX_ZIP_ENTRIES )) || die "$1 has $entries entries (limit $MAX_ZIP_ENTRIES)"
    (( bytes <= MAX_ZIP_BYTES )) || die "$1 expands to $bytes bytes (limit $MAX_ZIP_BYTES)"
}
