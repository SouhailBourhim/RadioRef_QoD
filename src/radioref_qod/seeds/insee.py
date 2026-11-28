"""Build the INSEE seeds: commune density grid and commune code passage.

Sources (Licence Ouverte 2.0, INSEE):
- Grille communale de densite, methode 2025, geographie au 01/01/2026
  https://www.insee.fr/fr/information/8571524
- Code officiel geographique (COG) au 01/01/2026: communes and commune changes
  https://www.insee.fr/fr/information/8740222

Outputs, committed in dbt/seeds/:
- insee_density_grid.csv: com_code, com_name, density_level (7 levels), density_label,
  density_level_3, cog_year
- commune_passage.csv: old_code, com_code, kind. ANFR uses some codes that are not
  current communes: Paris / Lyon / Marseille arrondissements (ARM), delegated or
  associated communes (COMD / COMA), and communes merged since (mvt). This table maps
  each to the current commune of the grid.

The downloaded files are checked against pinned SHA-256 sums so that a silent change on
insee.fr is noticed; pass update=True to accept new files (and review the diff).
"""

from __future__ import annotations

import csv
import hashlib
import io
import urllib.request
from dataclasses import dataclass
from pathlib import Path

USER_AGENT = "radioref-qod/0.1 (public data quality tool)"
COG_YEAR = 2026


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    sha256: str


SOURCES = {
    "grid": Source(
        "fichier_diffusion_2026.xlsx",
        "https://www.insee.fr/fr/statistiques/fichier/8571524/fichier_diffusion_2026.xlsx",
        "8ebf3011743db45ab94c4ffb74d1bcb06929f0076ecd5b8247011bca861ca978",
    ),
    "communes": Source(
        "v_commune_2026.csv",
        "https://www.insee.fr/fr/statistiques/fichier/8740222/v_commune_2026.csv",
        "7be1153de3a63df48fa0ca77f8490c8a0c5c9c4eb12f5cec1ca7f70b0237b1d3",
    ),
    "moves": Source(
        "v_mvt_commune_2026.csv",
        "https://www.insee.fr/fr/statistiques/fichier/8740222/v_mvt_commune_2026.csv",
        "8b339fad8232e97233af3fd9468715af845e2cf8b14cb67b24d9a301ef8645f1",
    ),
}


def download(source: Source, update: bool = False, timeout: float = 120) -> bytes:
    req = urllib.request.Request(source.url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != source.sha256 and not update:
        raise ValueError(
            f"{source.name}: SHA-256 {digest} differs from the pinned {source.sha256}. "
            "INSEE changed the file: review it, then rerun with update=True and pin the new sum."
        )
    return data


def read_grid(xlsx: bytes) -> list[dict[str, object]]:
    """Rows of the 'Maille communale' sheet (header row CODGEO, LIBGEO, ... DENS7)."""
    import openpyxl

    ws = openpyxl.load_workbook(io.BytesIO(xlsx), read_only=True)["Maille communale"]
    header: list[str] | None = None
    rows = []
    for values in ws.iter_rows(values_only=True):
        if header is None:
            if values and values[0] == "CODGEO":
                header = [str(v) for v in values]
            continue
        if not values or not values[0]:
            continue
        r = dict(zip(header, values))
        rows.append({
            "com_code": str(r["CODGEO"]),
            "com_name": r["LIBGEO"],
            "density_level": int(r["DENS7"]),
            "density_label": r["LIBDENS7"],
            "density_level_3": int(r["DENS"]),
            "cog_year": COG_YEAR,
        })
    if header is None:
        raise ValueError("header row CODGEO not found in 'Maille communale'")
    return rows


def build_passage(communes_csv: str, moves_csv: str) -> list[dict[str, str]]:
    """Map codes that are not current communes to the current commune."""
    communes = list(csv.DictReader(io.StringIO(communes_csv)))
    current = {r["COM"] for r in communes if r["TYPECOM"] == "COM"}
    passage: dict[str, tuple[str, str]] = {}
    for r in communes:
        if r["TYPECOM"] in ("ARM", "COMA", "COMD") and r["COMPARENT"] and r["COM"] not in current:
            passage[r["COM"]] = (r["COMPARENT"], r["TYPECOM"])

    # Commune changes, oldest first: follow each removed code to its latest successor.
    successor: dict[str, str] = {}
    for r in sorted(csv.DictReader(io.StringIO(moves_csv)), key=lambda r: r["DATE_EFF"]):
        if r["COM_AV"] and r["COM_AV"] != r["COM_AP"] and r["COM_AV"] not in current:
            successor[r["COM_AV"]] = r["COM_AP"]
    for old in successor:
        if old in passage:
            continue
        code, hops = old, 0
        while code not in current and code in successor and hops < 20:
            code, hops = successor[code], hops + 1
        if code in current:
            passage[old] = (code, "mvt")

    return [{"old_code": k, "com_code": v, "kind": kind} for k, (v, kind) in sorted(passage.items())]


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def build(seeds_dir: Path, update: bool = False) -> dict[str, int]:
    grid = read_grid(download(SOURCES["grid"], update))
    passage = build_passage(
        download(SOURCES["communes"], update).decode("utf-8"),
        download(SOURCES["moves"], update).decode("utf-8"),
    )
    write_csv(seeds_dir / "insee_density_grid.csv", grid)
    write_csv(seeds_dir / "commune_passage.csv", passage)
    return {"insee_density_grid": len(grid), "commune_passage": len(passage)}
