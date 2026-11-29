"""Check file headers, discovery and fingerprints (no database)."""

from pathlib import Path

import pytest

from radioref_qod.checks import catalog

HEADER = """\
-- id: RAD_003
-- family: radio
-- dimension: consistency
-- severity: high
-- title_fr: Géométrie de secteurs incohérente
-- description_fr: Deux secteurs adjacents espacés de moins de 60°
--   ou un trou angulaire de plus de 200°.
-- radio_impact_fr: Prédictions de couverture faussées.
-- entity: sector
select 'sector' as entity_type, 'x' as entity_key, null::jsonb as details;
"""


def write(tmp_path: Path, name: str, text: str) -> Path:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_header_parsed_with_continuation_lines(tmp_path):
    c = catalog.load(write(tmp_path, "RAD_003.sql", HEADER))
    assert c.check_id == "RAD_003" and c.entity == "sector" and c.severity == "high"
    assert c.description_fr == "Deux secteurs adjacents espacés de moins de 60° ou un trou angulaire de plus de 200°."
    assert c.sql.strip().endswith(";")


def test_example_check_is_valid():
    checks, errors = catalog.discover(Path(__file__).parent / "checks")
    assert errors == [] and [c.check_id for c in checks] == ["EX_001"]


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda t: t.replace("-- severity: high\n", ""), "missing or empty header key 'severity'"),
        (lambda t: t.replace("severity: high", "severity: critical"), "severity 'critical' is not one of"),
        (lambda t: t.replace("entity: sector", "entity: tower"), "entity 'tower' is not one of"),
        (lambda t: t.replace("title_fr: Géométrie de secteurs incohérente", "title_fr:"), "'title_fr'"),
        (lambda t: t.replace("id: RAD_003", "id: RAD_004"), "does not match the file name"),
        (lambda t: t.split("select")[0], "no SQL after the header"),
    ],
)
def test_invalid_headers_are_rejected(tmp_path, edit, message):
    with pytest.raises(catalog.CheckFileError, match=message):
        catalog.load(write(tmp_path, "RAD_003.sql", edit(HEADER)))


def test_header_stops_at_first_sql_line(tmp_path):
    text = HEADER.replace("select", "select -- id: DAT_001\n")
    assert catalog.parse_header(text)["id"] == "RAD_003"


def test_duplicate_key_rejected(tmp_path):
    with pytest.raises(catalog.CheckFileError, match="given twice"):
        catalog.load(write(tmp_path, "RAD_003.sql", "-- severity: low\n" + HEADER))


def test_discover_reports_invalid_files_and_sorts(tmp_path):
    write(tmp_path, "RAD_003.sql", HEADER)
    write(tmp_path, "DAT_001.sql", HEADER.replace("RAD_003", "DAT_001").replace("family: radio", "family: data"))
    write(tmp_path, "RAD_009.sql", "select 1;")
    checks, errors = catalog.discover(tmp_path)
    assert [c.check_id for c in checks] == ["DAT_001", "RAD_003"]
    assert len(errors) == 1 and errors[0].startswith("RAD_009.sql")
    assert [c.check_id for c in catalog.select(checks, family="data")] == ["DAT_001"]
    with pytest.raises(catalog.CheckFileError, match="unknown check id"):
        catalog.select(checks, only=["RAD_099"])


def test_fingerprint_is_stable_and_release_free():
    a = catalog.fingerprint("RAD_003", "sector", "0292750008-123")
    assert a == catalog.fingerprint("RAD_003", "sector", "0292750008-123")
    assert a != catalog.fingerprint("RAD_003", "sector", "0292750008-124")
    assert a != catalog.fingerprint("RAD_009", "sector", "0292750008-123")


def test_catalog_markdown_lists_checks(tmp_path):
    c = catalog.load(write(tmp_path, "RAD_003.sql", HEADER))
    md = catalog.catalog_markdown([c])
    assert "| RAD_003 | radio | consistency | high | sector |" in md
    assert "Impact radio" in md
