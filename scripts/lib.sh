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
