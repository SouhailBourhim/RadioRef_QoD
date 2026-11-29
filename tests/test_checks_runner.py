"""Check runner against the local database (marker: db). Run with `make test-db`.

Each test works on its own check ids (TST_*) and deletes its rows afterwards, so it can
run on the development database without touching real findings.
"""

from datetime import date
from pathlib import Path

import pytest

from radioref_qod.checks import catalog, runner

pytestmark = pytest.mark.db

HEADER = """\
-- id: {id}
-- family: data
-- dimension: validity
-- severity: low
-- title_fr: Test du runner
-- description_fr: Check de test.
-- radio_impact_fr: Aucun.
-- entity: site
"""


@pytest.fixture()
def conn():
    psycopg = pytest.importorskip("psycopg")
    from radioref_qod.db import connect

    try:
        c = connect(connect_timeout=3, autocommit=True)
    except psycopg.OperationalError as exc:
        pytest.skip(f"database not reachable: {exc}")
    if c.execute("select to_regclass('qod.result')").fetchone()[0] is None:
        pytest.skip("qod schema missing (make schema)")
    yield c
    for table in ("qod.result", "qod.check_run", "qod.exception"):
        c.execute(f"delete from {table} where check_id like 'TST\\_%'")
    c.execute("delete from qod.run r where not exists (select 1 from qod.check_run cr where cr.run_id = r.run_id)")
    c.execute("delete from qod.check_def where check_id like 'TST\\_%'")
    c.close()


def make_check(tmp_path: Path, check_id: str, sql: str) -> catalog.Check:
    p = tmp_path / f"{check_id}.sql"
    p.write_text(HEADER.format(id=check_id) + sql, encoding="utf-8")
    return catalog.load(p)


RELEASE = date(2000, 1, 31)  # any date: the test checks only read qod.release_id()


def test_results_fingerprints_and_waivers(conn, tmp_path):
    check = make_check(tmp_path, "TST_001", """
        select 'site' as entity_type, 'S' || g as entity_key,
               jsonb_build_object('release', qod.release_id(), 'pct', '10%') as details
        from generate_series(1, 3) g;""")
    first = runner.run(conn, [check], RELEASE)
    assert first.status == "ok" and first.checks[0].n_results == 3
    details = conn.execute("select details from qod.result where run_id = %s and entity_key = 'S1'",
                           (first.run_id,)).fetchone()[0]
    assert details == {"release": "2000-01-31", "pct": "10%"}

    runner.waive(conn, "TST_001", "S2", reason="genuine", author="test")
    second = runner.run(conn, [check], RELEASE)
    assert second.checks[0].n_waived == 1
    same = conn.execute(
        """select count(*) from qod.result a join qod.result b using (check_id, entity_key, fingerprint)
           where a.run_id = %s and b.run_id = %s""", (first.run_id, second.run_id)).fetchone()[0]
    assert same == 3


def test_expired_exception_is_ignored(conn, tmp_path):
    check = make_check(tmp_path, "TST_002", "select 'site' as entity_type, 'S1' as entity_key, null::jsonb as details;")
    runner.run(conn, [check], RELEASE)
    runner.waive(conn, "TST_002", "S1", reason="old", author="test", valid_until=date(2001, 1, 1))
    assert runner.run(conn, [check], RELEASE).checks[0].n_waived == 0


@pytest.mark.parametrize(
    ("sql", "error"),
    [
        ("select 'S1' as entity_key, null::jsonb as details;", "result columns must be"),
        ("select 'site' as entity_type, 'S1' as entity_key, null::jsonb as details from generate_series(1, 2);",
         "duplicate"),
        ("select 'site' as entity_type, null::text as entity_key, null::jsonb as details;", "must not be null"),
        ("create table qod.tst_should_not_exist (x int); select 'site' as entity_type, 'S' as entity_key, null::jsonb as details;",
         "read-only"),
        ("select 'site' as entity_type, 'S' as entity_key, null::jsonb as details from no_such_table;", "no_such_table"),
    ],
)
def test_contract_violations_are_recorded_and_the_run_goes_on(conn, tmp_path, sql, error):
    bad = make_check(tmp_path, "TST_003", sql)
    good = make_check(tmp_path, "TST_004", "select 'site' as entity_type, 'S1' as entity_key, null::jsonb as details;")
    outcome = runner.run(conn, [bad, good], RELEASE)
    assert outcome.status == "partial"
    assert outcome.checks[0].status == "error" and error in outcome.checks[0].error
    assert outcome.checks[1].status == "ok"
    assert conn.execute("select to_regclass('qod.tst_should_not_exist')").fetchone()[0] is None
