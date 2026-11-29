"""Write the fixture network (tests/fixtures/network.py) as an archived ANFR release.

Output, under <data_dir>/archive/<release>/, the layout scripts/fetch_release.sh produces:
- data.zip: SUP_STATION, SUP_SUPPORT, SUP_ANTENNE, SUP_EMETTEUR, SUP_BANDE (.txt);
- ref.zip: SUP_NATURE, SUP_EXPLOITANT, SUP_PROPRIETAIRE, SUP_TYPE_ANTENNE;
- SHA256SUMS and release.json.

It also writes <data_dir>/expected.json, the hits and decoys the fixture harness checks.
The files follow the ANFR format: `;` separator, uppercase header, decimal comma, DMS
coordinates with integer seconds, dd/mm/yyyy dates, UTF-8.

Usage: python -m tests.fixtures.build [data_dir]   (default tests/fixtures/build)
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

from tests.fixtures.network import RELEASE, Antenna, Station, build, to_dms

ROOT = Path(__file__).resolve().parents[2]

HEADERS = {
    "SUP_STATION": "STA_NM_ANFR;ADM_ID;DEM_NM_COMSIS;DTE_IMPLANTATION;DTE_MODIF;DTE_EN_SERVICE;STA_NM_USER",
    "SUP_SUPPORT": "SUP_ID;STA_NM_ANFR;NAT_ID;COR_NB_DG_LAT;COR_NB_MN_LAT;COR_NB_SC_LAT;COR_CD_NS_LAT;"
                   "COR_NB_DG_LON;COR_NB_MN_LON;COR_NB_SC_LON;COR_CD_EW_LON;SUP_NM_HAUT;TPO_ID;ADR_LB_LIEU;"
                   "ADR_LB_ADD1;ADR_LB_ADD2;ADR_LB_ADD3;ADR_NM_CP;COM_CD_INSEE",
    "SUP_ANTENNE": "STA_NM_ANFR;AER_ID;TAE_ID;AER_NB_DIMENSION;AER_FG_RAYON;AER_NB_AZIMUT;AER_NB_ALT_BAS;SUP_ID",
    "SUP_EMETTEUR": "EMR_ID;EMR_LB_SYSTEME;STA_NM_ANFR;AER_ID;EMR_DT_SERVICE",
    "SUP_BANDE": "STA_NM_ANFR;BAN_ID;EMR_ID;BAN_NB_F_DEB;BAN_NB_F_FIN;BAN_FG_UNITE",
    "SUP_NATURE": "NAT_ID;NAT_LB_NOM",
    "SUP_EXPLOITANT": "ADM_ID;ADM_LB_NOM",
    "SUP_PROPRIETAIRE": "TPO_ID;TPO_LB",
    "SUP_TYPE_ANTENNE": "TAE_ID;TAE_LB",
}

# Subsets of the real lookups (labels as in the ANFR reference files).
LOOKUPS = {
    "SUP_NATURE": [("0", "Sans nature"), ("8", "Intérieur galerie"), ("9", "Intérieur sous-terrain"),
                   ("10", "Tunnel"), ("21", "Pylône"), ("38", "Immeuble")],
    "SUP_EXPLOITANT": [("6", "BOUYGUES TELECOM"), ("23", "ORANGE"), ("137", "SFR"), ("240", "FREE MOBILE")],
    "SUP_PROPRIETAIRE": [("74", "Opérateur"), ("13", "Particulier")],
    "SUP_TYPE_ANTENNE": [("16", "Panneau"), ("17", "Antenne parabolique"), ("59", "Antenne indoor pour téléphonie mobile"),
                         ("79", "Antenne à faisceaux orientables"), ("80", "Tout en 1(panneau-faisceau orientable)")],
}


def fr(value) -> str:
    """Number with a decimal comma, integers without decimals; None -> empty field."""
    if value is None:
        return ""
    if float(value).is_integer():
        return str(int(value))
    return f"{value}".replace(".", ",")


def coord_fields(s: Station) -> list[str]:
    lat, lon = (s.lon, s.lat) if s.swap_lat_lon else (s.lat, s.lon)
    (ld, lm, ls), (od, om, os_) = to_dms(lat), to_dms(lon)
    return [str(ld), str(lm), s.lat_seconds or str(ls), "N" if lat >= 0 else "S",
            str(od), str(om), str(os_), "E" if lon >= 0 else "W"]


def rows(stations: list[Station]) -> dict[str, list[list[str]]]:
    out: dict[str, list[list[str]]] = {name: [] for name in HEADERS}
    for name, values in LOOKUPS.items():
        out[name] = [list(v) for v in values]
    for s in stations:
        out["SUP_STATION"].append([s.sta, str(s.adm), str(800000 + s.n), s.implantation, s.last_change or "",
                                   s.first_service, s.sta[:3]])
        out["SUP_SUPPORT"].append([str(s.sup_id), s.sta, str(s.nature), *coord_fields(s), fr(s.support_height),
                                   "74", f"Site fixture {s.n}", "", "", "", "29000", s.com])
        for a in s.antennas:
            if a.declared:
                out["SUP_ANTENNE"].append(antenna_row(s, a))
            for e in a.emitters:
                out["SUP_EMETTEUR"].append([str(e.emr_id), e.system, s.sta, str(a.aer_id), e.in_service or ""])
                for ban_id, (start, end, unit) in zip(e.ban_ids, e.blocks):
                    out["SUP_BANDE"].append([s.sta, str(ban_id), str(e.emr_id), fr(start), fr(end), unit])
    return out


def antenna_row(s: Station, a: Antenna) -> list[str]:
    azimuth = a.raw_azimuth if a.raw_azimuth is not None else ("" if a.azimuth is None else fr(round(a.azimuth)))
    return [s.sta, str(a.aer_id), str(a.tae), fr(a.dimension), a.rayon, azimuth, fr(a.height),
            str(a.sup_id or s.sup_id)]


def zip_bytes(files: dict[str, list[list[str]]]) -> bytes:
    buf = io.BytesIO()
    # Fixed timestamps: the same network gives byte-identical zips (stable checksums).
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            text = "\n".join([HEADERS[name]] + [";".join(r) for r in body]) + "\n"
            info = zipfile.ZipInfo(f"{name}.txt", date_time=(2026, 10, 31, 12, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, text.encode("utf-8"))
    return buf.getvalue()


def write(data_dir: Path) -> Path:
    stations, expected, decoys = build()
    tables = rows(stations)
    data = zip_bytes({k: tables[k] for k in ("SUP_STATION", "SUP_SUPPORT", "SUP_ANTENNE", "SUP_EMETTEUR", "SUP_BANDE")})
    ref = zip_bytes({k: tables[k] for k in ("SUP_NATURE", "SUP_EXPLOITANT", "SUP_PROPRIETAIRE", "SUP_TYPE_ANTENNE")})

    archive = data_dir / "archive" / RELEASE
    archive.mkdir(parents=True, exist_ok=True)
    (archive / "data.zip").write_bytes(data)
    (archive / "ref.zip").write_bytes(ref)
    (archive / "SHA256SUMS").write_text(
        f"{hashlib.sha256(data).hexdigest()}  data.zip\n{hashlib.sha256(ref).hexdigest()}  ref.zip\n")
    (archive / "release.json").write_text(json.dumps({
        "release_id": RELEASE,
        "label": "Fixtures RadioRef QoD (réseau synthétique)",
        "published_at": f"{RELEASE}T12:00:00+00:00",
        "data": {"url": "fixture://tests/fixtures/network.py", "filename": "data.zip"},
        "ref": {"url": "fixture://tests/fixtures/network.py", "filename": "ref.zip"},
        "duplicates": [],
    }, ensure_ascii=False))

    expected_path = data_dir / "expected.json"
    expected_path.write_text(json.dumps({
        "release_id": RELEASE,
        "expected": [e.__dict__ for e in expected],
        "decoys": [{"name": d.name, "stations": list(d.stations), "keys": list(d.keys)} for d in decoys],
        # Every id of each station, to recognise a result on a decoy whatever its entity type.
        "stations": {s.sta: {"sup_id": str(s.sup_id), "com": s.com,
                             "ids": sorted({str(e.emr_id) for a in s.antennas for e in a.emitters}
                                           | {str(b) for a in s.antennas for e in a.emitters for b in e.ban_ids})}
                     for s in stations},
    }, ensure_ascii=False, indent=2))
    return archive


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "tests" / "fixtures" / "build"
    path = write(target)
    print(f"fixture release written to {path}")
