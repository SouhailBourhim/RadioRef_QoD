"""Score the checks on the fixture network (marker: fixtures). Run with `make test-fixtures`.

`make fixtures` builds the fixture database and runs the checks; this module compares
the latest results of each check with tests/fixtures/build/expected.json:
- a check must flag exactly its expected entities (precision and recall 1);
- no check may flag a decoy (genuine-but-unusual configuration);
- a check whose file is not written yet is skipped.

The precision/recall table is written to output/checks_quality.md.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from radioref_qod.checks import catalog
from radioref_qod.config import PROJECT_ROOT

pytestmark = pytest.mark.fixtures

EXPECTED_FILE = PROJECT_ROOT / "tests" / "fixtures" / "build" / "expected.json"
QUALITY_FILE = PROJECT_ROOT / "output" / "checks_quality.md"


def _expected() -> dict:
    if not EXPECTED_FILE.exists():
        pytest.skip("no fixture build (run make fixtures)")
    return json.loads(EXPECTED_FILE.read_text(encoding="utf-8"))


def _check_ids() -> list[str]:
    ids = {c.check_id for c in catalog.discover()[0]}
    if EXPECTED_FILE.exists():
        ids |= {e["check"] for e in json.loads(EXPECTED_FILE.read_text(encoding="utf-8"))["expected"]}
    return sorted(ids)


@pytest.fixture(scope="module")
def conn():
    psycopg = pytest.importorskip("psycopg")
    from radioref_qod.db import connect

    try:
        c = connect(connect_timeout=3)
    except psycopg.OperationalError as exc:
        pytest.skip(f"database not reachable: {exc}")
    label = c.execute("select max(label) from meta.release").fetchone()[0] or ""
    if not label.startswith("Fixtures"):
        c.close()
        pytest.skip("not the fixture database (run with PGDATABASE=radioref_fixtures, i.e. make test-fixtures)")
    yield c
    c.close()


@pytest.fixture(scope="module")
def scores():
    rows: dict[str, tuple] = {}
    yield rows
    if rows:
        QUALITY_FILE.parent.mkdir(parents=True, exist_ok=True)
        lines = ["# Qualité des checks sur les fixtures", "",
                 "| Check | Attendus | Trouvés | VP | FP | FN | Leurres touchés | Précision | Rappel |",
                 "|---|---|---|---|---|---|---|---|---|"]
        for check_id in sorted(rows):
            n_exp, n_found, tp, fp, fn, decoys = rows[check_id]
            precision = f"{tp / n_found:.2f}" if n_found else "—"
            recall = f"{tp / n_exp:.2f}" if n_exp else "—"
            lines.append(f"| {check_id} | {n_exp} | {n_found} | {tp} | {fp} | {fn} | {decoys} | {precision} | {recall} |")
        QUALITY_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def latest_results(conn, check_id: str, release_id: str) -> set[tuple[str, str]] | None:
    """Results of the latest successful run of a check on the release, None if never run."""
    row = conn.execute(
        """
        select cr.run_id from qod.check_run cr join qod.run r using (run_id)
        where cr.check_id = %s and r.release_id = %s and cr.status = 'ok'
        order by cr.run_id desc limit 1
        """,
        (check_id, release_id),
    ).fetchone()
    if row is None:
        return None
    return set(conn.execute("select entity_type, entity_key from qod.result where run_id = %s and check_id = %s",
                            (row[0], check_id)).fetchall())


def decoy_hits(results: set[tuple[str, str]], expected: dict) -> list[str]:
    hits = []
    for d in expected["decoys"]:
        ids = {d_key for d_key in d["keys"]}
        for sta in d["stations"]:
            info = expected["stations"][sta]
            ids |= {sta, info["sup_id"], *info["ids"]}
        for entity_type, key in sorted(results):
            if key in ids or key.split(":")[0] in d["stations"]:
                hits.append(f"{d['name']}: {entity_type} {key}")
    return hits


@pytest.mark.parametrize("check_id", _check_ids())
def test_check_on_fixtures(conn, scores, check_id):
    expected = _expected()
    if not (catalog.CHECKS_DIR / f"{check_id}.sql").exists():
        pytest.skip(f"{check_id} not written yet (spec: docs/specs/checks/{check_id}.md)")
    found = latest_results(conn, check_id, expected["release_id"])
    if found is None:
        pytest.fail(f"{check_id} has no successful run on the fixtures: see qod.check_run (make fixtures)")
    wanted = {(e["entity_type"], e["key"]) for e in expected["expected"] if e["check"] == check_id}
    why = {(e["entity_type"], e["key"]): e["why"] for e in expected["expected"] if e["check"] == check_id}
    decoys = decoy_hits(found, expected)
    tp, fp, fn = found & wanted, found - wanted, wanted - found
    scores[check_id] = (len(wanted), len(found), len(tp), len(fp), len(fn), len(decoys))

    problems = []
    problems += [f"decoy flagged: {d}" for d in decoys]
    problems += [f"missed: {t} {k} ({why[(t, k)]})" for t, k in sorted(fn)]
    problems += [f"unexpected: {t} {k}" for t, k in sorted(fp)]
    assert not problems, f"{check_id} on the fixtures:\n  " + "\n  ".join(problems)
