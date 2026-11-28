"""Check files and their mandatory header (brief §6, decision D011).

A check is one .sql file whose first lines are `-- key: value` comments:

    -- id: RAD_003
    -- family: radio
    -- dimension: consistency
    -- severity: high
    -- title_fr: Géométrie de secteurs incohérente
    -- description_fr: Deux secteurs adjacents espacés de moins de 60° ...
    -- radio_impact_fr: Prédictions de couverture faussées ...
    -- entity: sector
    select ...

A long value may continue on the next comment lines, indented by at least two spaces
after `--`. The header ends at the first line that is not a comment. The query returns
exactly three columns, entity_type, entity_key and details (jsonb), for the release
given by qod.release_id().
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

from radioref_qod.config import PROJECT_ROOT

# RADIOREF_CHECKS_DIR points the runner and the fixture harness at another directory
# (e.g. a draft folder while writing a check).
CHECKS_DIR = Path(os.environ.get("RADIOREF_CHECKS_DIR") or PROJECT_ROOT / "sql" / "checks")

REQUIRED = ("id", "family", "dimension", "severity", "title_fr", "description_fr", "radio_impact_fr", "entity")
ALLOWED = {
    "family": {"data", "radio"},
    "dimension": {"completeness", "validity", "uniqueness", "integrity", "consistency", "plausibility"},
    "severity": {"low", "medium", "high"},
    "entity": {"support", "station", "antenna", "emitter", "carrier_block", "site", "site_layer", "sector", "cell",
               "fh_link"},
}
RESULT_COLUMNS = ("entity_type", "entity_key", "details")
ID_PATTERN = re.compile(r"^[A-Z]{2,4}_\d{3}$")

_KEY_LINE = re.compile(r"^--\s?([a-z_]+):\s*(.*)$")
_CONTINUATION = re.compile(r"^--\s{2,}(\S.*)$")


class CheckFileError(ValueError):
    """A check file whose header is missing or invalid."""


@dataclass(frozen=True)
class Check:
    check_id: str
    family: str
    dimension: str
    severity: str
    title_fr: str
    description_fr: str
    radio_impact_fr: str
    entity: str
    path: Path
    sql: str
    sql_sha256: str

    @property
    def relative_path(self) -> str:
        try:
            return str(self.path.relative_to(PROJECT_ROOT))
        except ValueError:
            return str(self.path)


def parse_header(text: str) -> dict[str, str]:
    """The `-- key: value` lines at the top of a check file."""
    header: dict[str, str] = {}
    last = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if not stripped.startswith("--"):
            break
        if m := _KEY_LINE.match(stripped):
            last = m.group(1)
            if last in header:
                raise CheckFileError(f"header key {last!r} given twice")
            header[last] = m.group(2).strip()
        elif last and (m := _CONTINUATION.match(stripped)):
            header[last] = f"{header[last]} {m.group(1).strip()}"
        else:
            last = None  # a free comment line ends any continuation
    return header


def validate(header: dict[str, str], path: Path) -> list[str]:
    """Problems with a header, empty if it is valid."""
    problems = []
    for key in REQUIRED:
        if not header.get(key):
            problems.append(f"missing or empty header key {key!r}")
    for key, allowed in ALLOWED.items():
        value = header.get(key)
        if value and value not in allowed:
            problems.append(f"{key} {value!r} is not one of {sorted(allowed)}")
    check_id = header.get("id")
    if check_id:
        if not ID_PATTERN.match(check_id):
            problems.append(f"id {check_id!r} does not look like DAT_001 / RAD_012")
        if check_id != path.stem:
            problems.append(f"id {check_id!r} does not match the file name {path.name!r}")
    return problems


def load(path: Path) -> Check:
    text = path.read_text(encoding="utf-8")
    header = parse_header(text)
    problems = validate(header, path)
    if problems:
        raise CheckFileError(f"{path.name}: " + "; ".join(problems))
    body = "\n".join(line for line in text.splitlines() if not line.strip().startswith("--")).strip()
    if not body:
        raise CheckFileError(f"{path.name}: no SQL after the header")
    return Check(
        check_id=header["id"],
        family=header["family"],
        dimension=header["dimension"],
        severity=header["severity"],
        title_fr=header["title_fr"],
        description_fr=header["description_fr"],
        radio_impact_fr=header["radio_impact_fr"],
        entity=header["entity"],
        path=path,
        sql=text,
        sql_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


def discover(directory: Path = CHECKS_DIR) -> tuple[list[Check], list[str]]:
    """All check files of a directory, sorted by id, and the errors of the invalid ones."""
    checks, errors = [], []
    for path in sorted(directory.glob("*.sql")):
        try:
            checks.append(load(path))
        except CheckFileError as exc:
            errors.append(str(exc))
    return sorted(checks, key=lambda c: c.check_id), errors


def select(checks: list[Check], family: str | None = None, only: list[str] | None = None) -> list[Check]:
    """Filter by family and by a list of ids; unknown ids raise."""
    if only:
        known = {c.check_id for c in checks}
        unknown = sorted(set(only) - known)
        if unknown:
            raise CheckFileError(f"unknown check id(s): {', '.join(unknown)}")
        checks = [c for c in checks if c.check_id in only]
    if family:
        checks = [c for c in checks if c.family == family]
    return checks


def fingerprint(check_id: str, entity_type: str, entity_key: str) -> str:
    """Stable id of a finding across releases: no release, no details."""
    return hashlib.md5(f"{check_id}|{entity_type}|{entity_key}".encode("utf-8")).hexdigest()  # noqa: S324 (not security)


def catalog_markdown(checks: list[Check]) -> str:
    """docs/checks_catalog.md, generated from the headers."""
    lines = [
        "# Checks catalog",
        "",
        "Generated by `radioref-qod checks catalog` from the headers of `sql/checks/*.sql`. Do not edit by hand.",
        "",
    ]
    if not checks:
        lines.append("No check written yet. Specs: `docs/specs/checks/`.")
        return "\n".join(lines) + "\n"
    lines += ["| ID | Famille | Dimension | Sévérité | Entité | Titre |", "|---|---|---|---|---|---|"]
    lines += [f"| {c.check_id} | {c.family} | {c.dimension} | {c.severity} | {c.entity} | {c.title_fr} |" for c in checks]
    for c in checks:
        lines += ["", f"## {c.check_id}: {c.title_fr}", "",
                  f"- **Description :** {c.description_fr}",
                  f"- **Impact radio :** {c.radio_impact_fr}",
                  f"- **Fichier :** `{c.relative_path}`"]
    return "\n".join(lines) + "\n"
