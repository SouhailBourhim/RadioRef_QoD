#!/usr/bin/env bash
# Download one ANFR release (data zip + reference zip) from data.gouv.fr into
# data/archive/<release_id>/, with release.json (source metadata) and SHA256SUMS.
#
# Idempotent: a release already archived with valid checksums, and not republished on
# data.gouv since, is not downloaded again (use --force to re-download). The data.gouv
# SHA-1 is verified when published. The archive directory appears complete or not at all.
#
# Usage: scripts/fetch_release.sh (--latest | --release YYYY-MM-DD) [--force]
# Exit codes: 0 ok, 1 error, 2 release not found.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

usage() { sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }

mode="" release="" force=0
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
        -h|--help) usage ;;
        *) die "unknown argument: $1" ;;
    esac
done
[[ -n "$mode" ]] || usage
[[ "$mode" == latest ]] || check_release_id "$release"

lock_data_dir
mkdir -p "$ARCHIVE_DIR"
# Staging directory next to the archive, so that publishing it is a rename on one filesystem.
tmp="$(mktemp -d "$ARCHIVE_DIR/.fetch-XXXXXX")"
trap 'rm -rf "$tmp"' EXIT

# Resolve the release on data.gouv (writes release.json, prints the release id).
if [[ "$mode" == latest ]]; then
    resolve_args=(--latest)
else
    resolve_args=(--release "$release")
fi
set +e
release_id="$("$PYTHON" -m radioref_qod.releases --dataset-id "$RADIOREF_DATASET_ID" \
    resolve "${resolve_args[@]}" --out "$tmp/release.json")"
rc=$?
set -e
[[ $rc -eq 0 ]] || { [[ $rc -eq 2 ]] && exit 2; die "could not resolve release"; }
log "release $release_id resolved"

dest="$ARCHIVE_DIR/$release_id"
if [[ $force -eq 0 && -f "$dest/SHA256SUMS" ]] && (cd "$dest" && sha256sum --quiet -c SHA256SUMS); then
    if "$PYTHON" -m radioref_qod.releases same "$dest/release.json" "$tmp/release.json"; then
        log "release $release_id already archived in $dest (checksums OK), nothing to do"
        exit 0
    fi
    log "release $release_id was republished on data.gouv (URL, SHA-1 or size changed), downloading again"
fi

field() { "$PYTHON" -m radioref_qod.releases field "$tmp/release.json" "$1"; }

download() {  # kind (data|ref)
    local kind="$1" url sha1 out
    url="$(field "$kind.url")"
    sha1="$(field "$kind.sha1")"
    out="$tmp/$kind.zip"
    # Only HTTPS from data.gouv.fr, and no redirect at all: data.gouv serves the zips
    # directly, so a redirect would lead somewhere unchecked.
    [[ "$url" =~ ^https://([a-z0-9-]+\.)*data\.gouv\.fr/ ]] || die "refusing a $kind URL outside data.gouv.fr: $url"
    log "downloading $kind zip: $url"
    local rc=0
    curl -fsSL --proto '=https' --max-redirs 0 \
        --retry 3 --retry-delay 5 --connect-timeout 30 -A "$USER_AGENT" -o "$out" "$url" || rc=$?
    [[ $rc -ne 47 ]] || die "data.gouv redirected the download, and redirects are refused: $url"
    [[ $rc -eq 0 ]] || die "download failed (curl exit $rc): $url"
    if [[ -n "$sha1" ]]; then
        echo "$sha1  $out" | sha1sum --quiet -c - || die "SHA-1 mismatch with data.gouv for $url"
    else
        log "no SHA-1 published for $kind zip, skipping that verification"
    fi
    check_zip_size "$out"
    unzip -tq "$out" >/dev/null || die "$kind zip is corrupt: $url"
}

download data
download ref
(cd "$tmp" && sha256sum data.zip ref.zip release.json > SHA256SUMS)

# Publish: swap the staging directory in, then drop the previous archive if any. If the
# second rename fails, the previous archive is put back.
old=""
if [[ -e "$dest" ]]; then
    old="$ARCHIVE_DIR/.old-$release_id-$$"
    mv "$dest" "$old"
fi
if ! mv "$tmp" "$dest"; then
    [[ -z "$old" ]] || mv "$old" "$dest"
    die "could not publish $dest (previous archive kept)"
fi
[[ -z "$old" ]] || rm -rf -- "$old"
log "archived release $release_id in $dest ($(du -sh "$dest" | cut -f1))"
echo "$release_id"
