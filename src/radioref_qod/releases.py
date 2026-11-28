"""Discover ANFR releases published on data.gouv.fr.

A release is one monthly extract: a data zip (SUP_SUPPORT, SUP_STATION, SUP_ANTENNE,
SUP_EMETTEUR, SUP_BANDE) and a reference zip (lookup tables). Its id is the extract
date in the file name: ``20261031-export-etalab-data.zip`` -> ``2026-10-31``, even
though data.gouv titles it "novembre 2026".

Only the naming used since 2018-09 is resolved:
``YYYYMMDD-export-etalab-{data,ref}.zip`` and the ``-1`` / ``-1-`` re-upload variants.
Older or irregular names (French month names, ``*_DATA.zip``, ``DDMMYYYY_*``) are
reported as unresolved so that a backfill can deal with them explicitly instead of
guessing an extract date.

Standard library only: the bash scripts call this module without the project venv
(``PYTHONPATH=src python3 -m radioref_qod.releases ...``).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

API_URL = "https://www.data.gouv.fr/api/1/datasets/{dataset_id}/"
DEFAULT_DATASET_ID = "551d4ff3c751df55da0cd89f"
# Generic client name: no personal details are sent to the API.
USER_AGENT = "radioref-qod/0.1 (public data quality tool)"

STANDARD_NAME = re.compile(r"^(?P<ymd>\d{8})-export-etalab-(?P<kind>data|ref)(?:-1-?)?\.zip$")


@dataclass(frozen=True)
class Resource:
    kind: str  # "data" or "ref"
    url: str
    filename: str
    title: str
    last_modified: str
    filesize: int | None
    sha1: str | None


@dataclass(frozen=True)
class Release:
    release_id: date
    data: Resource | None
    ref: Resource | None
    # Other resources with the same (date, kind) that were not chosen.
    duplicates: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        return self.data is not None and self.ref is not None


def fetch_dataset(dataset_id: str = DEFAULT_DATASET_ID, timeout: float = 60) -> dict[str, Any]:
    """Return the dataset metadata (with all resources) from the data.gouv API."""
    req = urllib.request.Request(API_URL.format(dataset_id=dataset_id), headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def _resource(raw: dict[str, Any], kind: str, filename: str) -> Resource:
    checksum = raw.get("checksum") or {}
    return Resource(
        kind=kind,
        url=raw["url"],
        filename=filename,
        title=(raw.get("title") or "").strip(),
        last_modified=raw.get("last_modified") or "",
        filesize=raw.get("filesize"),
        sha1=checksum.get("value") if checksum.get("type") == "sha1" else None,
    )


def parse_resources(dataset: dict[str, Any]) -> tuple[list[Release], list[dict[str, str]]]:
    """Group zip resources into releases.

    Returns (releases sorted by release_id, unresolved zip resources). When several
    resources share a (date, kind), the most recently modified one wins and the others
    are listed in ``Release.duplicates``.
    """
    found: dict[tuple[date, str], list[Resource]] = {}
    unresolved: list[dict[str, str]] = []
    for raw in dataset.get("resources", []):
        filename = raw["url"].rsplit("/", 1)[-1]
        if not filename.lower().endswith(".zip"):
            continue
        m = STANDARD_NAME.match(filename)
        if not m:
            unresolved.append({"filename": filename, "title": (raw.get("title") or "").strip()})
            continue
        try:
            rid = datetime.strptime(m["ymd"], "%Y%m%d").date()
        except ValueError:
            unresolved.append({"filename": filename, "title": (raw.get("title") or "").strip()})
            continue
        found.setdefault((rid, m["kind"]), []).append(_resource(raw, m["kind"], filename))

    releases: list[Release] = []
    for rid in sorted({rid for rid, _ in found}):
        chosen: dict[str, Resource | None] = {}
        dups: list[str] = []
        for kind in ("data", "ref"):
            candidates = sorted(found.get((rid, kind), []), key=lambda r: r.last_modified, reverse=True)
            chosen[kind] = candidates[0] if candidates else None
            dups.extend(r.filename for r in candidates[1:])
        releases.append(Release(rid, chosen["data"], chosen["ref"], tuple(dups)))
    return releases, unresolved


def resolve(releases: list[Release], release_id: date | None = None) -> Release:
    """Return the requested release, or the latest complete one when release_id is None."""
    if release_id is None:
        complete = [r for r in releases if r.complete]
        if not complete:
            raise LookupError("no complete release (data + ref zips) found")
        return complete[-1]
    for r in releases:
        if r.release_id == release_id:
            if not r.complete:
                missing = "data" if r.data is None else "ref"
                raise LookupError(f"release {release_id} has no {missing} zip")
            return r
    raise LookupError(f"release {release_id} not found among standard-named resources")


def to_manifest(release: Release, dataset_id: str) -> dict[str, Any]:
    """Metadata written next to the archived zips as release.json."""

    def res(r: Resource | None) -> dict[str, Any] | None:
        if r is None:
            return None
        return {
            "url": r.url,
            "filename": r.filename,
            "title": r.title,
            "last_modified": r.last_modified,
            "filesize": r.filesize,
            "sha1": r.sha1,
        }

    return {
        "release_id": release.release_id.isoformat(),
        "dataset_id": dataset_id,
        "label": release.data.title if release.data else None,
        "published_at": release.data.last_modified if release.data else None,
        "data": res(release.data),
        "ref": res(release.ref),
        "duplicates": list(release.duplicates),
        "resolved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


_CONTROL_CHARS = dict.fromkeys([*range(0x20), *range(0x7F, 0xA0)])


def printable(text: Any) -> str:
    """Text from data.gouv without control characters, safe to print to a terminal."""
    return str(text).translate(_CONTROL_CHARS)


SOURCE_FIELDS = ("url", "sha1", "filesize")


def same_source(archived: dict[str, Any], resolved: dict[str, Any]) -> bool:
    """True if both manifests point at the same published zips (URL, SHA-1 and size).

    data.gouv gives a republished file a new URL (timestamped path) and checksum, so a
    difference means the archive is stale even if its own SHA256SUMS still verify.
    """
    for kind in ("data", "ref"):
        a, b = archived.get(kind) or {}, resolved.get(kind) or {}
        if any(a.get(f) != b.get(f) for f in SOURCE_FIELDS):
            return False
    return True


def _get_path(obj: Any, dotted: str) -> Any:
    for part in dotted.split("."):
        obj = obj[part]
    return obj


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m radioref_qod.releases", description=__doc__.splitlines()[0])
    parser.add_argument("--dataset-id", default=DEFAULT_DATASET_ID)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="list releases (tab-separated)")
    p_list.add_argument("--unresolved", action="store_true", help="also list zip resources with irregular names")

    p_resolve = sub.add_parser("resolve", help="write release.json for one release and print its id")
    g = p_resolve.add_mutually_exclusive_group(required=True)
    g.add_argument("--latest", action="store_true")
    g.add_argument("--release", type=date.fromisoformat, metavar="YYYY-MM-DD")
    p_resolve.add_argument("--out", required=True, help="path of the release.json to write")

    p_field = sub.add_parser("field", help="print one field of a release.json (dotted path)")
    p_field.add_argument("manifest")
    p_field.add_argument("path")

    p_same = sub.add_parser("same", help="exit 0 if two release.json point at the same zips, else 1")
    p_same.add_argument("archived")
    p_same.add_argument("resolved")

    args = parser.parse_args(argv)

    if args.cmd == "field":
        with open(args.manifest, encoding="utf-8") as fh:
            value = _get_path(json.load(fh), args.path)
        print("" if value is None else value)
        return 0

    if args.cmd == "same":
        manifests = []
        for path in (args.archived, args.resolved):
            with open(path, encoding="utf-8") as fh:
                manifests.append(json.load(fh))
        return 0 if same_source(*manifests) else 1

    releases, unresolved = parse_resources(fetch_dataset(args.dataset_id))

    if args.cmd == "list":
        print("release_id\tcomplete\tdata_mb\tlabel\tduplicates")
        for r in releases:
            size = f"{(r.data.filesize or 0) / 1e6:.0f}" if r.data else "-"
            label = r.data.title if r.data else (r.ref.title if r.ref else "")
            print(f"{r.release_id}\t{'yes' if r.complete else 'no'}\t{size}\t{printable(label)}\t{printable(','.join(r.duplicates))}")
        if args.unresolved:
            print(f"\n# {len(unresolved)} zip resources with irregular names (not resolved):")
            for u in sorted(unresolved, key=lambda u: u["filename"]):
                print(f"# {printable(u['filename'])}\t{printable(u['title'])}")
        return 0

    try:
        release = resolve(releases, None if args.latest else args.release)
    except LookupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(to_manifest(release, args.dataset_id), fh, ensure_ascii=False)
    print(release.release_id.isoformat())
    return 0


if __name__ == "__main__":
    sys.exit(main())
