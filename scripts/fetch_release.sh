#!/usr/bin/env bash
# Download one ANFR release (data zip + reference zip) from data.gouv.fr into
# data/archive/<release_id>/, with release.json (source metadata) and SHA256SUMS.
#
# Idempotent: a release already archived with valid checksums is not downloaded again
# (use --force to re-download). The data.gouv SHA-1 is verified when published.
#
# Usage: scripts/fetch_release.sh (--latest | --release YYYY-MM-DD) [--force]
# Exit codes: 0 ok, 1 error, 2 release not found.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

usage() { sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }

mode="" release="" force=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --latest) mode=latest; shift ;;
        --release) mode=release; release="${2:-}"; shift 2 ;;
        --force) force=1; shift ;;
        -h|--help) usage ;;
        *) die "unknown argument: $1" ;;
    esac
done
[[ -n "$mode" ]] || usage
[[ "$mode" == latest ]] || check_release_id "$release"

mkdir -p "$ARCHIVE_DIR"
tmp="$(mktemp -d)"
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
    log "release $release_id already archived in $dest (checksums OK), nothing to do"
    exit 0
fi

field() { "$PYTHON" -m radioref_qod.releases field "$tmp/release.json" "$1"; }

download() {  # kind (data|ref)
    local kind="$1" url sha1 out
    url="$(field "$kind.url")"
    sha1="$(field "$kind.sha1")"
    out="$tmp/$kind.zip"
    log "downloading $kind zip: $url"
    curl -fsSL --retry 3 --retry-delay 5 --connect-timeout 30 -A "$USER_AGENT" -o "$out" "$url" \
        || die "download failed: $url"
    unzip -tq "$out" >/dev/null || die "$kind zip is corrupt: $url"
    if [[ -n "$sha1" ]]; then
        echo "$sha1  $out" | sha1sum --quiet -c - || die "SHA-1 mismatch with data.gouv for $url"
    else
        log "no SHA-1 published for $kind zip, skipping that verification"
    fi
}

download data
download ref

mkdir -p "$dest"
mv "$tmp/data.zip" "$tmp/ref.zip" "$tmp/release.json" "$dest/"
(cd "$dest" && sha256sum data.zip ref.zip > SHA256SUMS)
log "archived release $release_id in $dest ($(du -sh "$dest" | cut -f1))"
echo "$release_id"
