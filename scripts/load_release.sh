#!/usr/bin/env bash
# Load one archived ANFR release into raw.*, as one partition per table.
#
# Steps: verify SHA256SUMS, skip if meta.release already holds this release with the
# same checksums (unless --force), unzip into data/work/<release_id>/, check every file
# header against the raw DDL, then in ONE transaction: build a standalone table per
# file, COPY into it, assert its row count, attach it as the release partition, and
# upsert meta.release. Any failure rolls the whole release back.
#
# Usage: scripts/load_release.sh (--latest | --release YYYY-MM-DD) [--force] [--keep-work]
#   --latest     most recent complete release in data/archive/
#   --keep-work  keep the unzipped files in data/work/<release_id>/
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }

mode="" release="" force=0 keep_work=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --latest|--release)
            [[ -z "$mode" ]] || die "give only one of --latest or --release"
            if [[ "$1" == --latest ]]; then
                mode=latest; shift
            else
                [[ $# -ge 2 ]] || die "--release needs a date, YYYY-MM-DD"
                mode=release; release="$2"; shift 2
            fi ;;
        --force) force=1; shift ;;
        --keep-work) keep_work=1; shift ;;
        -h|--help) usage ;;
        *) die "unknown argument: $1" ;;
    esac
done
[[ -n "$mode" ]] || usage

# File paths are written into the generated SQL between single quotes.
[[ "$DATA_DIR" != *"'"* ]] || die "the data directory path must not contain a single quote: $DATA_DIR"
lock_data_dir
if [[ "$mode" == latest ]]; then
    release="$(latest_archived)" || die "no archived release in $ARCHIVE_DIR (run fetch first)"
fi
check_release_id "$release"
rid="$(compact_id "$release")"

src="$ARCHIVE_DIR/$release"
[[ -f "$src/SHA256SUMS" ]] || die "release $release is not archived in $src (run fetch first)"
(cd "$src" && sha256sum --quiet -c SHA256SUMS) || die "checksum verification failed in $src"
data_sha="$(awk '$2 == "data.zip" {print $1}' "$src/SHA256SUMS")"
ref_sha="$(awk '$2 == "ref.zip" {print $1}' "$src/SHA256SUMS")"

pg_isready -q -t 5 || die "database not reachable at $PGHOST:$PGPORT (make up)"
loaded="$(psql_q -At -c "select data_sha256 || ' ' || ref_sha256 from meta.release where release_id = date '$release'")"
if [[ $force -eq 0 && "$loaded" == "$data_sha $ref_sha" ]]; then
    log "release $release already loaded with the same checksums, nothing to do (use --force to reload)"
    exit 0
fi

work="$WORK_DIR/$release"
rm -rf "$work"
mkdir -p "$work"
[[ $keep_work -eq 1 ]] || trap 'rm -rf "$work"' EXIT
for zip in data.zip ref.zip; do
    check_zip_size "$src/$zip"
    unzip -q -o "$src/$zip" -d "$work"
done

sql="$work/load.sql"
{
    echo "\\set ON_ERROR_STOP on"
    echo "set client_min_messages = warning;"
    # Attaching partitions locks the parent tables: fail rather than queue behind a long
    # query (dbt, Metabase) holding them.
    echo "set lock_timeout = '60s';"
} > "$sql"
counts_json=""

for table in "${DATA_TABLES[@]}" "${REF_TABLES[@]}"; do
    upper="$(echo "$table" | tr '[:lower:]' '[:upper:]')"
    file="$(find "$work" -type f -iname "$upper.txt" | head -n1)"
    [[ -n "$file" ]] || die "$upper.txt missing from release $release"

    # Header must match the raw DDL exactly (lower-cased, same order): schema drift stops the load.
    expected="$(psql_q -At -c "select string_agg(column_name, ';' order by ordinal_position)
                               from information_schema.columns
                               where table_schema = 'raw' and table_name = '$table' and column_name <> 'release_id'")"
    [[ -n "$expected" ]] || die "raw.$table does not exist (make schema)"
    header="$(head -n1 "$file" | tr -d '\r' | tr '[:upper:]' '[:lower:]')"
    [[ "$header" == "$expected" ]] || die "header of $upper.txt differs from raw.$table
  file: $header
  ddl:  $expected"

    # COPY uses TEXT format: double quotes in the files are literal characters (e.g.
    # BOULEVARD DE L"EUROPE), not CSV quoting. Backslash is TEXT's escape character, so
    # escape any literal backslash first.
    if grep -q '\\' "$file"; then
        log "$upper.txt contains backslashes, escaping them for COPY"
        sed -i 's/\\/\\\\/g' "$file"
    fi
    n="$(awk 'NR > 1 && $0 != "" && $0 != "\r" {n++} END {print n + 0}' "$file")"
    counts_json+="${counts_json:+, }\"$table\": $n"
    part="raw.${table}_r${rid}"

    cat >> "$sql" <<SQL
-- $table: $n rows
drop table if exists $part;
create table $part (like raw.$table including defaults);
alter table $part alter column release_id set default date '$release';
\\copy $part ($(echo "$expected" | tr ';' ',')) from '$file' with (format text, delimiter ';', null '', header true, encoding 'UTF8')
select meta.assert_row_count('$part', $n) \\g /dev/null
alter table $part add constraint ${table}_r${rid}_release_ck check (release_id = date '$release');
alter table raw.$table attach partition $part for values in (date '$release');
SQL
done

# :'manifest' is release.json, passed with psql -v below (quoted as a literal by psql).
cat >> "$sql" <<SQL
insert into meta.release as r (release_id, label, published_at, data_url, ref_url, data_sha256, ref_sha256,
                               data_bytes, ref_bytes, row_counts, source_meta, loaded_at)
select date '$release',
       m ->> 'label',
       (m ->> 'published_at')::timestamptz,
       m -> 'data' ->> 'url',
       m -> 'ref' ->> 'url',
       '$data_sha', '$ref_sha',
       $(stat -c %s "$src/data.zip"), $(stat -c %s "$src/ref.zip"),
       '{$counts_json}'::jsonb,
       m,
       now()
from (select :'manifest'::jsonb as m) s
on conflict (release_id) do update
set label = excluded.label, published_at = excluded.published_at, data_url = excluded.data_url,
    ref_url = excluded.ref_url, data_sha256 = excluded.data_sha256, ref_sha256 = excluded.ref_sha256,
    data_bytes = excluded.data_bytes, ref_bytes = excluded.ref_bytes, row_counts = excluded.row_counts,
    source_meta = excluded.source_meta, loaded_at = excluded.loaded_at;
SQL

log "loading release $release into raw.* (single transaction)"
start=$SECONDS
psql_q --single-transaction -v manifest="$(cat "$src/release.json")" -f "$sql" || die "load of release $release failed: transaction rolled back, database unchanged"
log "release $release loaded in $((SECONDS - start)) s: {$counts_json}"

# Planner statistics for the new partitions (outside the transaction). The release is
# already committed: a failure here is a warning, and autovacuum analyzes later anyway.
for table in "${DATA_TABLES[@]}" "${REF_TABLES[@]}"; do
    echo "analyze raw.${table}_r${rid};"
done | psql_q || log "WARNING: analyze failed; release $release is loaded, autovacuum will analyze it later"
