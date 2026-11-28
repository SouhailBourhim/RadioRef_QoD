"""Integration tests on the loaded raw layer (marker: db). Run with `make test-db`."""

import pytest

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def conn():
    psycopg = pytest.importorskip("psycopg")
    from radioref_qod.db import connect

    try:
        c = connect(connect_timeout=3)
    except psycopg.OperationalError as exc:
        pytest.skip(f"database not reachable: {exc}")
    n = c.execute("select count(*) from meta.release").fetchone()[0]
    if n == 0:
        pytest.skip("no release loaded")
    yield c
    c.close()


def test_every_raw_table_is_partitioned_by_release(conn):
    rows = conn.execute(
        """
        select c.relname, count(i.inhrelid)
        from pg_class c
        join pg_namespace n on n.oid = c.relnamespace and n.nspname = 'raw'
        left join pg_inherits i on i.inhparent = c.oid
        where c.relkind = 'p'
        group by c.relname
        """
    ).fetchall()
    loaded = conn.execute("select count(*) from meta.release").fetchone()[0]
    assert len(rows) == 9
    assert all(n == loaded for _, n in rows), rows


def test_text_format_keeps_literal_quotes(conn):
    # Addresses contain literal double quotes (e.g. BOULEVARD DE L"EUROPE): a CSV-mode COPY
    # would have swallowed them or failed. They must survive the load.
    n = conn.execute("select count(*) from raw.sup_support where adr_lb_add1 like '%\"%' or adr_lb_lieu like '%\"%'").fetchone()[0]
    assert n > 0


def test_decimal_comma_and_blank_values_kept_as_delivered(conn):
    # Raw is untouched: decimal commas remain, a blank radiation flag stays ' ' (not NULL).
    assert conn.execute("select count(*) from raw.sup_bande where ban_nb_f_deb like '%,%'").fetchone()[0] > 0
    assert conn.execute("select count(*) from raw.sup_antenne where aer_fg_rayon = ' '").fetchone()[0] > 0


def test_unicode_survives(conn):
    # Files are UTF-8: accented labels must decode correctly (e.g. 'Château d''eau').
    labels = [r[0] for r in conn.execute("select nat_lb_nom from raw.sup_nature").fetchall()]
    assert any("Château" in label for label in labels)
