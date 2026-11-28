"""radioref-qod command line.

fetch and load wrap the bash scripts in scripts/ so that there is a single
implementation, usable from cron without Python packaging.
"""

from __future__ import annotations

import subprocess
from datetime import date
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
