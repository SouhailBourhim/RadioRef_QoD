"""Release discovery: grouping data.gouv resources into releases."""

from datetime import date

import pytest

from radioref_qod.releases import parse_resources, printable, resolve, same_source, to_manifest

BASE = "https://static.data.gouv.fr/resources/donnees-sur-les-installations-radioelectriques-de-plus-de-5-watts-1"


def res(filename, title, last_modified, sha1=None, filesize=1000):
    return {
        "url": f"{BASE}/x/{filename}",
        "title": title,
        "last_modified": last_modified,
        "filesize": filesize,
        "checksum": {"type": "sha1", "value": sha1} if sha1 else None,
    }


DATASET = {
    "resources": [
        res("20261031-export-etalab-data.zip", "Tables supports antennes émetteurs bandes novembre 2026",
            "2026-11-06T08:30:15+00:00", sha1="abc"),
        res("20261031-export-etalab-ref.zip", "Tables de référence novembre 2026", "2026-11-06T08:30:20+00:00"),
        res("20260930-export-etalab-data.zip", "Tables supports antennes émetteurs bandes octobre 2026",
            "2026-10-06T08:24:45+00:00"),
        res("20260930-export-etalab-ref.zip", "Tables de référence octobre 2026", "2026-10-06T08:24:51+00:00"),
        # A data zip published without its reference zip.
        res("20261130-export-etalab-data.zip", "Tables supports antennes émetteurs bandes décembre 2026",
            "2026-12-06T08:00:00+00:00"),
        # Re-upload variant with a "-1" suffix, plus a later duplicate of the same extract.
        res("20250630-export-etalab-data-1.zip", "Tables supports antennes émetteurs bandes juillet 2025",
            "2025-07-07T00:00:00+00:00"),
        res("20250630-export-etalab-ref-1.zip", "Tables de référence juillet 2025", "2025-07-07T00:00:00+00:00"),
        res("20250630-export-etalab-data.zip", "Tables supports antennes émetteurs bandes juillet 2025 (bis)",
            "2025-07-09T00:00:00+00:00"),
        res("20250131-export-etalab-data-1-.zip", "Tables supports antennes émetteurs bandes Février 2025",
            "2025-02-06T00:00:00+00:00"),
        # Irregular names: not resolved, reported instead.
        res("tables-supports-antennes-emetteurs-bandes-octobre-2024.zip",
            "Tables supports antennes emetteurs bandes Octobre 2024", "2024-10-04T00:00:00+00:00"),
        res("31052018_Export_Etalab_Data.zip", "Tables supports antennes emetteurs bandes juin 2018",
            "2018-06-05T00:00:00+00:00"),
        # Not a zip: ignored.
        res("2019-08-description-des-tables.pdf", "Description des tables", "2019-09-04T00:00:00+00:00"),
    ]
}


def test_groups_standard_names_by_extract_date():
    releases, _ = parse_resources(DATASET)
    ids = [r.release_id for r in releases]
    assert ids == sorted(ids)
    assert ids == [date(2025, 1, 31), date(2025, 6, 30), date(2026, 9, 30), date(2026, 10, 31), date(2026, 11, 30)]


def test_extract_date_differs_from_published_month():
    releases, _ = parse_resources(DATASET)
    nov = next(r for r in releases if r.release_id == date(2026, 10, 31))
    assert "novembre 2026" in nov.data.title
    assert nov.data.sha1 == "abc" and nov.ref.sha1 is None


def test_irregular_names_are_reported_not_guessed():
    _, unresolved = parse_resources(DATASET)
    names = {u["filename"] for u in unresolved}
    assert names == {"tables-supports-antennes-emetteurs-bandes-octobre-2024.zip", "31052018_Export_Etalab_Data.zip"}


def test_duplicates_keep_most_recent_and_are_listed():
    releases, _ = parse_resources(DATASET)
    r = next(r for r in releases if r.release_id == date(2025, 6, 30))
    assert r.data.filename == "20250630-export-etalab-data.zip"
    assert r.duplicates == ("20250630-export-etalab-data-1.zip",)
    assert r.ref.filename == "20250630-export-etalab-ref-1.zip"


def test_latest_skips_incomplete_release():
    releases, _ = parse_resources(DATASET)
    assert resolve(releases).release_id == date(2026, 10, 31)


def test_resolve_specific_and_errors():
    releases, _ = parse_resources(DATASET)
    assert resolve(releases, date(2026, 9, 30)).complete
    with pytest.raises(LookupError, match="no ref zip"):
        resolve(releases, date(2026, 11, 30))
    with pytest.raises(LookupError, match="not found"):
        resolve(releases, date(2020, 1, 31))


def test_manifest_contents():
    releases, _ = parse_resources(DATASET)
    m = to_manifest(resolve(releases), "551d4ff3c751df55da0cd89f")
    assert m["release_id"] == "2026-10-31"
    assert m["label"].endswith("novembre 2026")
    assert m["published_at"] == "2026-11-06T08:30:15+00:00"
    assert m["data"]["filename"] == "20261031-export-etalab-data.zip"
    assert m["ref"]["filename"] == "20261031-export-etalab-ref.zip"


def test_same_source_ignores_resolution_time_but_not_republication():
    releases, _ = parse_resources(DATASET)
    archived = to_manifest(resolve(releases), "551d4ff3c751df55da0cd89f")
    again = {**archived, "resolved_at": "2030-01-01T00:00:00+00:00"}
    assert same_source(archived, again)
    republished = {**archived, "data": {**archived["data"], "url": archived["data"]["url"] + "?v2", "sha1": "f" * 40}}
    assert not same_source(archived, republished)
    assert not same_source(archived, {**archived, "ref": None})


def test_printable_strips_terminal_control_characters():
    assert printable("novembre 2026\x1b[2J\r\x9b") == "novembre 2026[2J"
    assert printable("Château d'eau é") == "Château d'eau é"
