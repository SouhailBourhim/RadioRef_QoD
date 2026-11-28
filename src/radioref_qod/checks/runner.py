"""Run checks for one release and store their findings in qod.* (decisions D010, D011).

Each check runs in its own read-only transaction, with qod.release_id set and a
statement timeout, so a check can neither write nor hang the run. Its rows are then
written to qod.result in a separate transaction, with their fingerprint, and marked
with the matching exception when one is still valid. A failing check is recorded as
an error and the run goes on.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import date

import psycopg
from psycopg.types.json import Jsonb

from radioref_qod.checks.catalog import RESULT_COLUMNS, Check, fingerprint
from radioref_qod.config import PROJECT_ROOT

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT_S = 600


@dataclass
class CheckOutcome:
    check_id: str
    status: str  # ok | error
    n_results: int = 0
    n_waived: int = 0
    duration_ms: int = 0
    error: str | None = None


@dataclass
class RunOutcome:
    run_id: int
    release_id: date
    status: str
    checks: list[CheckOutcome] = field(default_factory=list)


def git_sha() -> str | None:
    """Commit of the working tree, read from .git without running git."""
    git = PROJECT_ROOT / ".git"
    try:
        head = (git / "HEAD").read_text().strip()
        if not head.startswith("ref: "):
            return head
        ref = head[5:]
        if (git / ref).exists():
            return (git / ref).read_text().strip()
        for line in (git / "packed-refs").read_text().splitlines():
            if line.endswith(" " + ref):
                return line.split()[0]
    except OSError:
        pass
    return None


def upsert_definitions(conn: psycopg.Connection, checks: list[Check]) -> None:
    with conn.transaction():
        for c in checks:
            conn.execute(
                """
                insert into qod.check_def (check_id, family, dimension, severity, title_fr, description_fr,
                                           radio_impact_fr, entity, file_path, sql_sha256, updated_at)
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
                on conflict (check_id) do update set
                    family = excluded.family, dimension = excluded.dimension, severity = excluded.severity,
                    title_fr = excluded.title_fr, description_fr = excluded.description_fr,
                    radio_impact_fr = excluded.radio_impact_fr, entity = excluded.entity,
                    file_path = excluded.file_path, sql_sha256 = excluded.sql_sha256, updated_at = now()
                """,
                (c.check_id, c.family, c.dimension, c.severity, c.title_fr, c.description_fr,
                 c.radio_impact_fr, c.entity, c.relative_path, c.sql_sha256),
            )


def execute_check(conn: psycopg.Connection, check: Check, release_id: date,
                  timeout_s: int = DEFAULT_TIMEOUT_S) -> list[tuple]:
    """Rows of one check, from a read-only transaction. Raises on SQL or contract errors."""
    with conn.transaction():
        conn.execute("set transaction read only")
        conn.execute("select set_config('statement_timeout', %s, true)", (f"{timeout_s}s",))
        conn.execute("select set_config('qod.release_id', %s, true)", (release_id.isoformat(),))
        cur = conn.execute(check.sql)
        if cur.description is None:
            raise ValueError("the check returned no result set (its last statement must be a SELECT)")
        columns = tuple(d.name for d in cur.description)
        if columns != RESULT_COLUMNS:
            raise ValueError(f"result columns must be {RESULT_COLUMNS}, got {columns}")
        rows = cur.fetchall()
    keys = [(r[0], r[1]) for r in rows]
    if any(t is None or k is None for t, k in keys):
        raise ValueError("entity_type and entity_key must not be null")
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate (entity_type, entity_key): return one row per entity")
    return rows


def store_results(conn: psycopg.Connection, run_id: int, check: Check, release_id: date,
                  rows: list[tuple]) -> int:
    """Insert the rows of a check; returns how many are covered by a valid exception."""
    with conn.transaction():
        with conn.cursor().copy(
            "copy qod.result (run_id, check_id, release_id, entity_type, entity_key, fingerprint, details) from stdin"
        ) as copy:
            for entity_type, entity_key, details in rows:
                if isinstance(details, str):
                    details = json.loads(details)
                copy.write_row((run_id, check.check_id, release_id, str(entity_type), str(entity_key),
                                fingerprint(check.check_id, str(entity_type), str(entity_key)),
                                Jsonb(details) if details is not None else None))
        cur = conn.execute(
            """
            update qod.result r set exception_id = e.exception_id
            from (
                select distinct on (fingerprint) fingerprint, exception_id
                from qod.exception
                where check_id = %(check_id)s and (valid_until is null or valid_until >= current_date)
                order by fingerprint, created_at desc
            ) e
            where r.run_id = %(run_id)s and r.check_id = %(check_id)s and r.fingerprint = e.fingerprint
            """,
            {"run_id": run_id, "check_id": check.check_id},
        )
        return cur.rowcount


def run(conn: psycopg.Connection, checks: list[Check], release_id: date, args: dict | None = None,
        timeout_s: int = DEFAULT_TIMEOUT_S) -> RunOutcome:
    """Run the checks for one release. The connection must be in autocommit mode."""
    conn.autocommit = True
    upsert_definitions(conn, checks)
    run_id = conn.execute(
        "insert into qod.run (release_id, git_sha, args) values (%s, %s, %s) returning run_id",
        (release_id, git_sha(), Jsonb(args or {})),
    ).fetchone()[0]
    outcome = RunOutcome(run_id=run_id, release_id=release_id, status="running")

    for check in checks:
        start = time.monotonic()
        try:
            rows = execute_check(conn, check, release_id, timeout_s)
            waived = store_results(conn, run_id, check, release_id, rows)
            result = CheckOutcome(check.check_id, "ok", n_results=len(rows), n_waived=waived)
        except (psycopg.Error, ValueError) as exc:
            log.error("%s failed: %s", check.check_id, exc)
            result = CheckOutcome(check.check_id, "error", error=str(exc).strip())
        result.duration_ms = int((time.monotonic() - start) * 1000)
        conn.execute(
            """
            insert into qod.check_run (run_id, check_id, sql_sha256, status, n_results, n_waived, duration_ms, error)
            values (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (run_id, check.check_id, check.sql_sha256, result.status, result.n_results, result.n_waived,
             result.duration_ms, result.error),
        )
        log.info("%s: %s, %d result(s), %d waived, %.1f s", check.check_id, result.status,
                 result.n_results, result.n_waived, result.duration_ms / 1000)
        outcome.checks.append(result)

    n_errors = sum(c.status == "error" for c in outcome.checks)
    outcome.status = "ok" if n_errors == 0 else ("failed" if n_errors == len(outcome.checks) else "partial")
    conn.execute("update qod.run set finished_at = now(), status = %s where run_id = %s", (outcome.status, run_id))
    return outcome


def waive(conn: psycopg.Connection, check_id: str, entity_key: str, reason: str, author: str,
          valid_until: date | None = None, entity_type: str | None = None) -> int:
    """Record an exception for one entity of a check; returns its id.

    The entity type defaults to the check's declared entity (qod.check_def.entity), so
    the check must have been run at least once.
    """
    row = conn.execute("select entity from qod.check_def where check_id = %s", (check_id,)).fetchone()
    if row is None:
        raise LookupError(f"check {check_id} is not in qod.check_def (run it once first)")
    entity_type = entity_type or row[0]
    with conn.transaction():
        return conn.execute(
            """
            insert into qod.exception (check_id, entity_key, fingerprint, reason, author, valid_until)
            values (%s, %s, %s, %s, %s, %s) returning exception_id
            """,
            (check_id, entity_key, fingerprint(check_id, entity_type, entity_key), reason, author, valid_until),
        ).fetchone()[0]
