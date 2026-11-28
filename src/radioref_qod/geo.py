"""Load reference geography into geo.*: commune contours for DAT_005.

Source (Licence Ouverte 2.0): Etalab "contours administratifs" 2026, communes simplified
to 5 m, derived from IGN ADMIN EXPRESS COG 2026 (same COG vintage as the INSEE seeds).
  https://etalab-datasets.geo.data.gouv.fr/contours-administratifs/2026/geojson/
A 5 m simplification is well below the 50 m buffer DAT_005 uses and below the ~30 m
precision of ANFR coordinates (integer DMS seconds).

The file is cached in data/geo/ and checked against a pinned SHA-256, like the INSEE
seeds; pass update=True to accept a new file. The IGN FlatGeobuf / GeoPackage editions
were not used: the GeoPackage comes as .7z (no extractor in the stack) and PostGIS 3.5
crashed reading the 456 MB FlatGeobuf (decision D014).
"""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

from radioref_qod.seeds.insee import Source, download

COMMUNES = Source(
    "communes-5m.geojson.gz",
    "https://etalab-datasets.geo.data.gouv.fr/contours-administratifs/2026/geojson/communes-5m.geojson.gz",
    "0a315fa7707bd66c779e703a2de2d5ab88e53303df02e1aabde5071f7230a362",
)


def fetch(cache_dir: Path, source: Source = COMMUNES, update: bool = False) -> Path:
    """The source file in cache_dir, downloaded if missing or not matching its checksum."""
    path = cache_dir / source.name
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == source.sha256:
        return path
    data = download(source, update=update, timeout=900)
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)
    return path


def read_communes(path: Path, departements: set[str] | None = None) -> list[tuple[str, str, str | None, str, str | None, str]]:
    """(com_code, com_name, departement, kind, parent_com_code, geometry GeoJSON) per feature,
    optionally only for some departements (the fixtures load Bretagne only)."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        features = json.load(f)["features"]
    rows = []
    for feat in features:
        p = feat["properties"]
        if departements and p.get("departement") not in departements:
            continue
        parent = p.get("commune")
        rows.append((p["code"], p["nom"], p.get("departement"),
                     "arrondissement" if parent else "commune", parent, json.dumps(feat["geometry"])))
    return rows


def load_communes(conn, rows) -> int:
    """Replace geo.commune with the given rows, in one transaction."""
    with conn.transaction():
        conn.execute("create temp table commune_in (com_code text, com_name text, departement text, kind text, "
                     "parent_com_code text, geojson text) on commit drop")
        with conn.cursor().copy("copy commune_in from stdin") as copy:
            for row in rows:
                copy.write_row(row)
        conn.execute("truncate geo.commune")
        n = conn.execute(
            """
            insert into geo.commune (com_code, com_name, departement, kind, parent_com_code, is_metropole,
                                     geom_4326, geom_2154)
            select com_code, com_name, departement, kind, parent_com_code, metro,
                   g, case when metro then st_transform(g, 2154) end
            from (
                select *, left(com_code, 2) not in ('97', '98') as metro,
                       st_multi(st_setsrid(st_geomfromgeojson(geojson), 4326)) as g
                from commune_in
            ) c
            """
        ).rowcount
        conn.execute("analyze geo.commune")
    return n
