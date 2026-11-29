"""radioref-qod command line.

fetch and load wrap the bash scripts in scripts/ so that there is a single
implementation, usable from cron without Python packaging.
"""

from __future__ import annotations

import subprocess
from datetime import date
from pathlib import Path
from typing import Optional

import typer

from radioref_qod import releases as rel
from radioref_qod.config import PROJECT_ROOT, get_settings

app = typer.Typer(no_args_is_help=True, add_completion=False, help=__doc__.splitlines()[0])


def _run_script(name: str, *args: str) -> None:
    # argv list, no shell: `name` is one of two literal script names and the only user
    # value is a release id normalised by _release_args, so nothing can inject a command.
    # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
    result = subprocess.run([str(PROJECT_ROOT / "scripts" / name), *args], cwd=PROJECT_ROOT)
    if result.returncode != 0:
        raise typer.Exit(result.returncode)


def _release_args(release: Optional[str], latest: bool) -> list[str]:
    if bool(release) == latest:
        raise typer.BadParameter("give exactly one of --release YYYY-MM-DD or --latest")
    if latest:
        return ["--latest"]
    try:
        release_id = date.fromisoformat(release)
    except ValueError:
        raise typer.BadParameter(f"release must be a date, YYYY-MM-DD, got {release!r}") from None
    return ["--release", release_id.isoformat()]


def _loaded_releases() -> dict[date, str] | None:
    """Releases already in meta.release, or None if the database cannot be queried."""
    try:
        from radioref_qod.db import connect

        with connect(connect_timeout=3) as conn:
            rows = conn.execute("select release_id, loaded_at::date::text from meta.release").fetchall()
        return {r[0]: r[1] for r in rows}
    except Exception as exc:  # the listing is still useful without the database
        typer.echo(f"warning: cannot read meta.release, 'loaded' is unknown ({type(exc).__name__}: {exc})", err=True)
        return None


@app.command("releases")
def releases_cmd(
    limit: int = typer.Option(12, help="show the N most recent releases (0 = all)"),
    unresolved: bool = typer.Option(False, help="also list zips with irregular names"),
) -> None:
    """List ANFR releases available on data.gouv.fr, and which ones are loaded."""
    s = get_settings()
    found, irregular = rel.parse_resources(rel.fetch_dataset(s.radioref_dataset_id))
    if not found:
        typer.echo(f"no standard-named release found ({len(irregular)} zips with irregular names)")
        return
    loaded = _loaded_releases()
    shown = found if limit == 0 else found[-limit:]
    typer.echo(f"{'release_id':<12} {'complete':<9} {'data MB':>7}  {'loaded':<11} label")
    for r in shown:
        size = f"{(r.data.filesize or 0) / 1e6:.0f}" if r.data else "-"
        label = r.data.title if r.data else (r.ref.title if r.ref else "")
        typer.echo(
            f"{r.release_id.isoformat():<12} {'yes' if r.complete else 'no':<9} {size:>7}  "
            f"{'?' if loaded is None else loaded.get(r.release_id, '-'):<11} {rel.printable(label)}"
        )
    typer.echo(f"\n{len(found)} standard-named releases ({found[0].release_id} -> {found[-1].release_id}), "
               f"{len(irregular)} zips with irregular names.")
    if unresolved:
        for u in sorted(irregular, key=lambda u: u["filename"]):
            typer.echo(f"  {rel.printable(u['filename']):<60} {rel.printable(u['title'])}")


@app.command()
def fetch(
    release: Optional[str] = typer.Option(None, help="extract date, YYYY-MM-DD"),
    latest: bool = typer.Option(False, help="the latest complete release"),
    force: bool = typer.Option(False, help="download again even if archived"),
) -> None:
    """Download a release into data/archive/<release_id>/ (checksum-verified)."""
    _run_script("fetch_release.sh", *_release_args(release, latest), *(["--force"] if force else []))


@app.command()
def load(
    release: Optional[str] = typer.Option(None, help="extract date, YYYY-MM-DD"),
    latest: bool = typer.Option(False, help="the most recent archived release"),
    force: bool = typer.Option(False, help="reload even if already loaded with the same checksums"),
) -> None:
    """Load an archived release into raw.* (one partition per table, single transaction)."""
    _run_script("load_release.sh", *_release_args(release, latest), *(["--force"] if force else []))


map_app = typer.Typer(no_args_is_help=True, help="Maps of the radio model for visual checks.")
app.add_typer(map_app, name="map")


@map_app.command("site")
def map_site(
    sta_nm_anfr: str = typer.Argument(..., help="station id, e.g. 0292750005"),
    release: Optional[str] = typer.Option(None, help="extract date YYYY-MM-DD (default: latest in ref)"),
    radius: int = typer.Option(5000, help="show the operator's other sites within this many metres"),
) -> None:
    """Write output/maps/<station>_<release>.html: sectors, antennas and nearby sites."""
    from radioref_qod.report import site_map

    release_id = date.fromisoformat(release) if release else None
    try:
        site = site_map.load_site(sta_nm_anfr, release_id, radius)
    except LookupError as exc:
        raise typer.BadParameter(str(exc)) from None
    out = PROJECT_ROOT / "output" / "maps" / f"{sta_nm_anfr}_{site['release_id']}.html"
    site_map.render(site, out)
    typer.echo(f"{out} ({len(site['sectors'])} sectors, {len(site['antennas'])} antennas, "
               f"{len(site['neighbours'])} sites within {radius} m)")


seeds_app = typer.Typer(no_args_is_help=True, help="Build dbt seeds from external public files.")
app.add_typer(seeds_app, name="seeds")


@seeds_app.command("insee")
def seeds_insee(
    update: bool = typer.Option(False, help="accept INSEE files whose SHA-256 changed (review the diff)"),
) -> None:
    """Build dbt/seeds/insee_density_grid.csv and commune_passage.csv from INSEE files."""
    from radioref_qod.seeds import insee

    counts = insee.build(PROJECT_ROOT / "dbt" / "seeds", update=update)
    for name, n in counts.items():
        typer.echo(f"{name}.csv: {n:,} rows")


geo_app = typer.Typer(no_args_is_help=True, help="Reference geography in geo.* (commune contours).")
app.add_typer(geo_app, name="geo")


@geo_app.command("communes")
def geo_communes(
    update: bool = typer.Option(False, help="accept a source file whose SHA-256 changed (review it)"),
    departements: Optional[str] = typer.Option(None, help="only these departements, comma-separated (e.g. 22,29,35,56)"),
) -> None:
    """Load geo.commune: commune contours COG 2026 (Etalab, from IGN ADMIN EXPRESS COG)."""
    from radioref_qod import geo
    from radioref_qod.db import connect

    path = geo.fetch(get_settings().data_dir / "geo", update=update)
    rows = geo.read_communes(path, set(departements.split(",")) if departements else None)
    with connect() as conn:
        n = geo.load_communes(conn, rows)
    typer.echo(f"geo.commune: {n:,} contours from {path.name}")


checks_app = typer.Typer(no_args_is_help=True, help="QoD checks: sql/checks/*.sql, results in qod.*.")
app.add_typer(checks_app, name="checks")


def _catalog(directory: Optional[Path]):
    from radioref_qod.checks import catalog

    checks, errors = catalog.discover(directory or catalog.CHECKS_DIR)
    for e in errors:
        typer.echo(f"invalid check: {e}", err=True)
    return checks, errors


@checks_app.command("list")
def checks_list(directory: Optional[Path] = typer.Option(None, "--dir", help="check directory (default sql/checks)")) -> None:
    """List the checks with their family, severity and title."""
    checks, errors = _catalog(directory)
    for c in checks:
        typer.echo(f"{c.check_id:<8} {c.family:<5} {c.severity:<6} {c.entity:<13} {c.title_fr}")
    typer.echo(f"{len(checks)} check(s)" + (f", {len(errors)} invalid" if errors else ""))
    if errors:
        raise typer.Exit(1)


@checks_app.command("validate")
def checks_validate(directory: Optional[Path] = typer.Option(None, "--dir", help="check directory (default sql/checks)")) -> None:
    """Validate the check headers (no database needed). Exit 1 if any is invalid."""
    checks, errors = _catalog(directory)
    if errors:
        raise typer.Exit(1)
    typer.echo(f"{len(checks)} check header(s) valid")


@checks_app.command("run")
def checks_run(
    release: Optional[str] = typer.Option(None, help="extract date, YYYY-MM-DD (default: latest in ref.site)"),
    family: Optional[str] = typer.Option(None, help="only this family: data or radio"),
    only: Optional[list[str]] = typer.Option(None, help="only this check id (repeatable)"),
    directory: Optional[Path] = typer.Option(None, "--dir", help="check directory (default sql/checks)"),
    timeout: int = typer.Option(600, help="statement timeout per check, in seconds"),
) -> None:
    """Run the checks for one release; findings go to qod.result."""
    import logging

    from radioref_qod.checks import catalog, runner
    from radioref_qod.db import connect

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    checks, errors = _catalog(directory)
    if errors:
        raise typer.Exit(1)
    try:
        checks = catalog.select(checks, family, only)
    except catalog.CheckFileError as exc:
        raise typer.BadParameter(str(exc)) from None
    if not checks:
        typer.echo("no check to run")
        return
    with connect(autocommit=True) as conn:
        if release:
            release_id = date.fromisoformat(release)
        else:
            release_id = conn.execute("select max(release_id) from ref.site").fetchone()[0]
            if release_id is None:
                raise typer.BadParameter("ref.site is empty: run make dbt-build first")
        outcome = runner.run(conn, checks, release_id, {"family": family, "only": only}, timeout)
    typer.echo(f"run {outcome.run_id}, release {outcome.release_id}: {outcome.status}")
    for c in outcome.checks:
        detail = f"{c.n_results:>7,} result(s), {c.n_waived:,} waived" if c.status == "ok" else c.error
        typer.echo(f"  {c.check_id:<8} {c.status:<5} {c.duration_ms / 1000:>6.1f} s  {detail}")
    if outcome.status != "ok":
        raise typer.Exit(1)


@checks_app.command("waive")
def checks_waive(
    check: str = typer.Option(..., help="check id, e.g. RAD_003"),
    entity: str = typer.Option(..., help="entity_key as returned by the check"),
    reason: str = typer.Option(..., help="why this is a genuine configuration"),
    author: str = typer.Option(..., help="who validated it"),
    until: Optional[str] = typer.Option(None, help="expiry date, YYYY-MM-DD (default: none)"),
    entity_type: Optional[str] = typer.Option(None, help="entity_type, if not the check's declared entity"),
) -> None:
    """Record an exception: later results with this fingerprint are kept but marked as waived."""
    from radioref_qod.checks import runner
    from radioref_qod.db import connect

    valid_until = date.fromisoformat(until) if until else None
    with connect() as conn:
        try:
            exception_id = runner.waive(conn, check, entity, reason, author, valid_until, entity_type)
        except LookupError as exc:
            raise typer.BadParameter(str(exc)) from None
    typer.echo(f"exception {exception_id} recorded for {check} {entity}")


@checks_app.command("catalog")
def checks_catalog(directory: Optional[Path] = typer.Option(None, "--dir", help="check directory (default sql/checks)")) -> None:
    """Write docs/checks_catalog.md from the check headers."""
    from radioref_qod.checks import catalog

    checks, errors = _catalog(directory)
    if errors:
        raise typer.Exit(1)
    out = PROJECT_ROOT / "docs" / "checks_catalog.md"
    out.write_text(catalog.catalog_markdown(checks), encoding="utf-8")
    typer.echo(f"{out} ({len(checks)} check(s))")


@app.command()
def status() -> None:
    """Show loaded releases and their row counts."""
    from radioref_qod.db import connect

    with connect() as conn:
        rows = conn.execute(
            """
            select release_id, label, loaded_at, row_counts
            from meta.release
            order by release_id desc
            """
        ).fetchall()
    if not rows:
        typer.echo("no release loaded")
        return
    for release_id, label, loaded_at, counts in rows:
        typer.echo(f"{release_id}  {rel.printable(label)}  (loaded {loaded_at:%Y-%m-%d %H:%M})")
        for table, n in sorted(counts.items()):
            typer.echo(f"    {table:<18} {n:>10,}")


if __name__ == "__main__":
    app()
