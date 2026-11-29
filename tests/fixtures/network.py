"""Synthetic fixture network: known radio errors and genuine-but-unusual decoys (brief §13).

The network is plain data. tests/fixtures/build.py writes it as an ANFR release
(the nine SUP_*.txt files, zipped like a real download) that goes through the real
loader, dbt and the check runner, in a separate database (decision D013).

- **Errors:** each one is on its own site, so its expected hits are not blurred by
  another error. An Expect names the check and the entity it must flag.
- **Decoys:** genuine configurations that no check may flag. A Decoy lists the
  stations, and optionally extra entity keys, that must not appear in any result.

Entity keys follow docs/specs/checks/README.md:
- `sta_nm_anfr` for a site or station;
- `sup_id` for a support;
- `sta_nm_anfr:aer_id` for an antenna, or an FH dish in fh_link;
- `emr_id` for an emitter or cell;
- `ban_id` for a carrier block;
- `sta_nm_anfr:layer` for a site layer.

Coordinates are points inside each commune's COG 2026 contour, so DAT_005 only fires
where an error is planted.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

RELEASE = "2026-10-31"
IN_SERVICE = "15/06/2022"

# Operator codes inside STA_NM_ANFR (departement + operator + number) and ADM_ID.
BOUYGUES, ORANGE, SFR, FREE = 6, 23, 137, 240
STA_CODE = {BOUYGUES: "275", ORANGE: "229", SFR: "270", FREE: "099"}

# Licensed blocks (MHz) used by the fixtures, as in dbt/seeds/licensed_bands.csv.
FDD = {
    (BOUYGUES, "LTE 700"): ((718, 723), (773, 778)),
    (BOUYGUES, "5G NR 700"): ((718, 723), (773, 778)),
    (BOUYGUES, "LTE 800"): ((832, 842), (791, 801)),
    (BOUYGUES, "UMTS 900"): ((880.1, 888.8), (925.1, 933.8)),
    (BOUYGUES, "LTE 1800"): ((1765, 1785), (1860, 1880)),
    (BOUYGUES, "LTE 2600"): ((2535, 2550), (2655, 2670)),
    (ORANGE, "LTE 800"): ((852, 862), (811, 821)),
    (ORANGE, "LTE 1800"): ((1710, 1730), (1805, 1825)),
    (SFR, "LTE 800"): ((842, 852), (801, 811)),
    (SFR, "LTE 1800"): ((1730, 1750), (1825, 1845)),
    (FREE, "LTE 1800"): ((1750, 1765), (1845, 1860)),
}
POOLED_800 = ((834.5, 854.5), (793.5, 813.5))
NR3500 = {BOUYGUES: (3570, 3640)}
# Retired 900 MHz layout (before 08/02/2025): RAD_015.
UMTS900_OLD = ((880.1, 889.9), (925.1, 934.9))
EBAND = (71125, 71375)
FH23 = (22400, 22428)


# --- model --------------------------------------------------------------------------

@dataclass
class Emitter:
    system: str
    blocks: list[tuple]                 # (start, end, unit); start/end None = empty field
    in_service: str | None = IN_SERVICE
    emr_id: int = 0
    ban_ids: list[int] = field(default_factory=list)


@dataclass
class Antenna:
    emitters: list[Emitter]
    azimuth: float | None = None        # None = empty field
    tae: int = 16                       # 16 panel, 17 dish, 59 indoor, 79 AAS
    dimension: float = 2.7
    height: float = 30.0
    rayon: str = "D"
    raw_azimuth: str | None = None      # written as is (e.g. "360"), overrides azimuth
    aer_id: int = 0
    sup_id: int | None = None           # default: the station's support
    declared: bool = True               # False: emitters refer to it, no antenna row (DAT_003)


@dataclass
class Station:
    n: int                              # fixture number, drives all ids
    adm: int
    com: str
    lat: float
    lon: float
    antennas: list[Antenna]
    dept: str = "029"
    nature: int = 21                    # 21 pylône, 9 intérieur souterrain
    support_height: float = 40.0
    implantation: str = "10/03/2015"
    last_change: str | None = "20/06/2025"
    first_service: str = "15/06/2016"
    sup_id: int = 0
    swap_lat_lon: bool = False          # DAT_005 error
    lat_seconds: str | None = None      # written as is (e.g. "60"): DAT_004 error
    note: str = ""

    @property
    def sta(self) -> str:
        return f"{self.dept}{STA_CODE[self.adm]}{self.n:04d}"


@dataclass(frozen=True)
class Expect:
    check: str
    entity_type: str
    key: str
    why: str


@dataclass(frozen=True)
class Decoy:
    name: str
    stations: tuple[str, ...]
    keys: tuple[str, ...] = ()          # extra keys that must not be flagged


# --- builders -----------------------------------------------------------------------

def emitter(adm: int, system: str, in_service: str | None = IN_SERVICE, blocks=None) -> Emitter:
    if blocks is None:
        if system == "5G NR 3500":
            blocks = [NR3500[adm]]
        else:
            blocks = list(FDD[(adm, system)])
    return Emitter(system, [(a, b, "M") for a, b in blocks], in_service)


BOUYGUES_PANEL = ("LTE 800", "UMTS 900", "LTE 1800", "LTE 2600")


def sector(adm: int, azimuth: float, systems=BOUYGUES_PANEL, aas: bool = True, aas_offset: float = 0,
           aas_in_service: str | None = IN_SERVICE) -> list[Antenna]:
    """A multiband panel and, optionally, an NR 3500 AAS on the same azimuth."""
    out = [Antenna([emitter(adm, s) for s in systems], azimuth)]
    if aas:
        out.append(Antenna([emitter(adm, "5G NR 3500", aas_in_service)], (azimuth + aas_offset) % 360,
                           tae=79, dimension=0.8, height=31.0))
    return out


def tri(adm: int = BOUYGUES, azimuths=(0, 120, 240), **kw) -> list[Antenna]:
    return [a for az in azimuths for a in sector(adm, az, **kw)]


def dish(bands: list[tuple[float, float]], azimuth: float = 0.0) -> Antenna:
    return Antenna([Emitter("FH", [(a, b, "M")]) for a, b in bands], azimuth, tae=17, dimension=0.6, height=25.0)


# --- geometry (as the files will carry it: integer DMS seconds) --------------------

def to_dms(value: float) -> tuple[int, int, int]:
    v = abs(value)
    d = int(v)
    m = int((v - d) * 60)
    s = round(((v - d) * 60 - m) * 60)
    if s == 60:
        s, m = 0, m + 1
    if m == 60:
        m, d = 0, d + 1
    return d, m, s


def from_dms(value: float) -> float:
    d, m, s = to_dms(value)
    return math.copysign(d + m / 60 + s / 3600, value)


def bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial great-circle bearing, degrees from true north."""
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def point_dishes(a: Station, b: Station, bands) -> tuple[Antenna, Antenna]:
    """A dish on each station, pointing at the other (rounded to the integer degree, as ANFR)."""
    la, oa, lb, ob = from_dms(a.lat), from_dms(a.lon), from_dms(b.lat), from_dms(b.lon)
    da, db = dish(bands, round(bearing(la, oa, lb, ob)) % 360), dish(bands, round(bearing(lb, ob, la, oa)) % 360)
    a.antennas.append(da)
    b.antennas.append(db)
    return da, db


# --- the network --------------------------------------------------------------------

def build() -> tuple[list[Station], list[Expect], list[Decoy]]:
    st: dict[str, Station] = {}

    def add(key: str, s: Station) -> Station:
        st[key] = s
        return s

    # Reference site, also the sea-facing decoy: sector 240 faces the Rade de Brest.
    add("brest", Station(1, BOUYGUES, "29019", 48.41032, -4.49171, tri()))

    # DAT_001: directional mobile antenna without azimuth.
    s = add("dat001_az", Station(2, BOUYGUES, "29075", 48.43186, -4.39660, tri()))
    s.antennas.append(Antenna([emitter(BOUYGUES, "LTE 700")], None))
    # DAT_001: band row without frequencies (LTE 2600 DL row empty).
    s = add("dat001_freq", Station(3, BOUYGUES, "29103", 48.44929, -4.26618, tri()))
    s.antennas[0].emitters[3].blocks[1] = (None, None, "M")
    # DAT_002: two identical panels (same azimuth, height, type, systems).
    s = add("dat002", Station(4, BOUYGUES, "29151", 48.59716, -3.81264, tri()))
    s.antennas.append(Antenna([emitter(BOUYGUES, x) for x in BOUYGUES_PANEL], 120))
    # DAT_003: emitter on an antenna the station does not declare.
    s = add("dat003", Station(5, BOUYGUES, "22113", 48.74358, -3.47605, tri(), dept="022"))
    orphan = Antenna([emitter(BOUYGUES, "LTE 700")], 120)
    s.antennas.append(orphan)
    # DAT_004: azimuth declared as 360.
    s = add("dat004_az", Station(6, BOUYGUES, "29024", 48.27169, -3.56356, tri()))
    s.antennas[0].raw_azimuth = "360"
    s.antennas[1].raw_azimuth = "360"
    # DAT_004: latitude seconds = 60.
    add("dat004_dms", Station(7, BOUYGUES, "29039", 47.89740, -3.91567, tri(), lat_seconds="60"))
    # DAT_005: latitude and longitude swapped.
    add("dat005", Station(8, BOUYGUES, "29046", 48.08023, -4.32199, tri(), swap_lat_lon=True))
    # DAT_006: emitter never in service, station last authorised 3.5 years before the release.
    s = add("dat006", Station(9, BOUYGUES, "29233", 47.85551, -3.55272, tri(), last_change="15/03/2023"))
    s.antennas[0].emitters.append(emitter(BOUYGUES, "LTE 700", in_service=None))
    # DAT_007: panel top 38 m on a 30 m support.
    s = add("dat007", Station(10, BOUYGUES, "29241", 47.94920, -3.79949, tri(), support_height=30.0))
    s.antennas[0].height = 35.3
    # RAD_001: LTE 2600 declared on Orange's block.
    s = add("rad001_lic", Station(11, BOUYGUES, "29158", 47.81293, -4.33882, tri()))
    s.antennas[0].emitters[3] = emitter(BOUYGUES, "LTE 2600", blocks=[(2515, 2535), (2635, 2655)])
    # RAD_001: "LTE 800" with 1800 MHz frequencies (another 3GPP band).
    s = add("rad001_band", Station(12, BOUYGUES, "29214", 47.93269, -4.36679, tri()))
    s.antennas[2].emitters[0] = emitter(BOUYGUES, "LTE 800", blocks=list(FDD[(BOUYGUES, "LTE 1800")]))
    # RAD_002: LTE 1800 UL/DL 105 MHz apart instead of 95 (both blocks inside the licence).
    s = add("rad002_dup", Station(13, BOUYGUES, "29168", 48.03453, -4.67205, tri()))
    s.antennas[2].emitters[2] = emitter(BOUYGUES, "LTE 1800", blocks=[(1765, 1775), (1870, 1880)])
    # RAD_002: NR 3500 block written in kHz units with MHz values (3.57 MHz once converted).
    s = add("rad002_unit", Station(14, BOUYGUES, "29239", 48.71353, -3.98380, tri()))
    s.antennas[1].emitters[0].blocks = [(3570, 3640, "K")]
    # RAD_002: UMTS 900 with its UL and DL rows each declared twice.
    s = add("rad002_dupblock", Station(23, BOUYGUES, "29189", 48.36318, -4.38040, tri()))
    s.antennas[0].emitters[1].blocks = s.antennas[0].emitters[1].blocks * 2
    # RAD_003: two sectors 40 degrees apart on a tri-sector site.
    add("rad003", Station(15, BOUYGUES, "29232", 47.99642, -4.11109, tri(azimuths=(0, 40, 240))))
    # RAD_004: LTE 1800 missing on sector 3; decoy: UMTS 900 (retiring) missing on sector 2.
    s = add("rad004", Station(16, BOUYGUES, "29150", 47.80545, -3.65590,
                              sector(BOUYGUES, 0) + sector(BOUYGUES, 120, ("LTE 800", "LTE 1800", "LTE 2600"))
                              + sector(BOUYGUES, 240, ("LTE 800", "UMTS 900", "LTE 2600"))))
    # RAD_009: NR 3500 AAS 12 degrees off its panel.
    add("rad009_aas", Station(17, BOUYGUES, "35288", 48.64281, -1.98967,
                              sector(BOUYGUES, 10) + sector(BOUYGUES, 130, aas_offset=12) + sector(BOUYGUES, 250),
                              dept="035"))
    # RAD_009: NR radiating with no LTE anchor on the site.
    add("rad009_anchor", Station(18, BOUYGUES, "35047", 48.02447, -1.74257,
                                 tri(systems=("5G NR 700",)), dept="035"))
    # RAD_015: UMTS 900 still declared on the 900 MHz layout retired on 08/02/2025.
    s = add("rad015", Station(19, BOUYGUES, "22278", 48.51060, -2.76072, tri(), dept="022"))
    for a in s.antennas:
        for e in a.emitters:
            if e.system == "UMTS 900":
                e.blocks = [(x, y, "M") for x, y in UMTS900_OLD]
    # RAD_012: E-band hop of about 12 km (Saint-Divy - Brest).
    a = add("rad012_long_a", Station(20, BOUYGUES, "29245", 48.45285, -4.32732, tri()))
    b = add("rad012_long_b", Station(21, BOUYGUES, "29019", 48.39500, -4.46300, tri()))
    long_a, long_b = point_dishes(a, b, [EBAND])
    # RAD_012: dish pointing out to sea with no far end.
    s = add("rad012_unpaired", Station(22, BOUYGUES, "29042", 48.24297, -4.47166, tri()))
    lonely = dish([FH23], 300)
    s.antennas.append(lonely)

    # Decoys -------------------------------------------------------------------------
    # Dual-band FH dish (23 GHz + E-band) on a 4 km hop: two emitters on one dish.
    c = add("fh_dual_a", Station(101, BOUYGUES, "29026", 48.20182, -4.08905, tri()))
    d = add("fh_dual_b", Station(102, BOUYGUES, "29263", 48.23585, -4.07223, tri()))
    point_dishes(c, d, [FH23, EBAND])
    # Corridor site: 0 / 90 / 180 (gaps 90, 90, 180).
    add("corridor", Station(103, BOUYGUES, "56121", 47.75041, -3.37418, tri(azimuths=(0, 90, 180)), dept="056"))
    # Underground metro site: negative heights on an underground support, indoor antennas.
    add("metro", Station(104, BOUYGUES, "35238", 48.10500, -1.67500,
                         [Antenna([emitter(BOUYGUES, "LTE 1800"), emitter(BOUYGUES, "LTE 2600")], None,
                                  tae=59, dimension=0.3, height=-12.0, rayon="N"),
                          Antenna([emitter(BOUYGUES, "LTE 1800"), emitter(BOUYGUES, "LTE 2600")], None,
                                  tae=59, dimension=0.3, height=-14.0, rayon="N")],
                         dept="035", nature=9, support_height=0.0))
    # Four-operator site with the pooled LTE 800 carrier, plus LTE/NR DSS on Bouygues' 700 MHz block.
    vannes = []
    for adm, extra in ((BOUYGUES, ("LTE 700", "5G NR 700")), (ORANGE, ()), (SFR, ()), (FREE, ())):
        ants = []
        for az in (20, 140, 260):
            ems = [emitter(adm, "LTE 800", blocks=list(POOLED_800)), emitter(adm, "LTE 1800")]
            ems += [emitter(adm, x) for x in extra]
            ants.append(Antenna(ems, az))
        vannes.append(add(f"pooled_{adm}", Station(105, adm, "56260", 47.65828, -2.74850, ants, dept="056")))
    # RAN sharing: one physical panel (same AER_ID) declared by Bouygues and SFR.
    carnac_b = add("shared_b", Station(106, BOUYGUES, "56034", 47.60481, -3.06762,
                                       tri(systems=("LTE 800", "LTE 1800"), aas=False), dept="056"))
    carnac_s = add("shared_s", Station(106, SFR, "56034", 47.60481, -3.06762,
                                       tri(SFR, systems=("LTE 800", "LTE 1800"), aas=False), dept="056"))
    # Island site (Ouessant).
    add("island", Station(107, BOUYGUES, "29155", 48.45954, -5.09083, tri()))
    # Authorised, not yet in service: NR 3500 AAS authorised last month.
    add("authorised", Station(108, BOUYGUES, "22093", 48.48926, -2.47292, tri(aas_in_service=None),
                              dept="022", last_change="15/09/2026"))
    # Four sectors, uneven spacing: 0 / 70 / 160 / 250.
    add("four_sectors", Station(109, BOUYGUES, "35238", 48.12500, -1.69500, tri(azimuths=(0, 70, 160, 250)),
                                dept="035"))

    stations = list(st.values())
    assign_ids(stations)
    # Shared support and shared antenna ids for the multi-operator decoys.
    for s in vannes[1:]:
        s.sup_id = vannes[0].sup_id
    carnac_s.sup_id = carnac_b.sup_id
    for ab, as_ in zip(carnac_b.antennas, carnac_s.antennas):
        as_.aer_id = ab.aer_id
    # The orphan emitter's antenna is not declared: keep the emitter, drop the antenna row.
    orphan.declared = False
    orphan_emitter = orphan.emitters[0]

    def k_ant(s: Station, a: Antenna) -> str:
        return f"{s.sta}:{a.aer_id}"

    S = st
    expected = [
        Expect("DAT_001", "antenna", k_ant(S["dat001_az"], S["dat001_az"].antennas[-1]), "directional, no azimuth"),
        Expect("DAT_001", "carrier_block", str(S["dat001_freq"].antennas[0].emitters[3].ban_ids[1]), "no frequency"),
        Expect("DAT_002", "antenna", k_ant(S["dat002"], S["dat002"].antennas[-1]), "twin of the sector 2 panel"),
        Expect("DAT_003", "emitter", str(orphan_emitter.emr_id), "antenna not declared"),
        Expect("DAT_004", "antenna", k_ant(S["dat004_az"], S["dat004_az"].antennas[0]), "azimuth 360"),
        Expect("DAT_004", "antenna", k_ant(S["dat004_az"], S["dat004_az"].antennas[1]), "azimuth 360 (AAS)"),
        Expect("DAT_004", "support", str(S["dat004_dms"].sup_id), "latitude seconds = 60"),
        Expect("DAT_005", "support", str(S["dat005"].sup_id), "latitude and longitude swapped"),
        Expect("DAT_006", "emitter", str(S["dat006"].antennas[0].emitters[-1].emr_id), "never in service, 3.5 years"),
        Expect("DAT_007", "antenna", k_ant(S["dat007"], S["dat007"].antennas[0]), "top 38 m on a 30 m support"),
        Expect("RAD_001", "cell", str(S["rad001_lic"].antennas[0].emitters[3].emr_id), "Orange's 2600 block"),
        Expect("RAD_001", "cell", str(S["rad001_band"].antennas[2].emitters[0].emr_id), "LTE 800 on B3"),
        Expect("RAD_002", "cell", str(S["rad002_dup"].antennas[2].emitters[2].emr_id), "duplex spacing 105"),
        Expect("RAD_002", "cell", str(S["rad002_unit"].antennas[1].emitters[0].emr_id), "kHz unit, MHz values"),
        Expect("RAD_002", "cell", str(S["rad002_dupblock"].antennas[0].emitters[1].emr_id), "UL and DL rows twice"),
        Expect("RAD_003", "site", S["rad003"].sta, "sectors 0 and 40"),
        Expect("RAD_004", "site_layer", f"{S['rad004'].sta}:LTE1800", "LTE 1800 on 2 of 3 sectors"),
        Expect("RAD_009", "antenna", k_ant(S["rad009_aas"], S["rad009_aas"].antennas[3]), "AAS 12 deg off"),
        Expect("RAD_009", "site", S["rad009_anchor"].sta, "NR without LTE"),
        Expect("RAD_012", "fh_link", k_ant(S["rad012_unpaired"], lonely), "no far end"),
        Expect("RAD_012", "fh_link", min(k_ant(S["rad012_long_a"], long_a), k_ant(S["rad012_long_b"], long_b)),
               "E-band hop of 12 km"),
        Expect("RAD_015", "site", S["rad015"].sta, "UMTS 900 on the pre-2025 layout"),
    ]
    decoys = [
        Decoy("sea-facing sector (reference site)", (S["brest"].sta,)),
        Decoy("dual-band FH dish, 4 km hop", (S["fh_dual_a"].sta, S["fh_dual_b"].sta)),
        Decoy("corridor site 0/90/180", (S["corridor"].sta,)),
        Decoy("underground metro site", (S["metro"].sta,)),
        Decoy("four-operator pooled LTE 800 and LTE/NR 700 DSS", tuple(s.sta for s in vannes)),
        Decoy("RAN-shared panels (Bouygues + SFR)", (carnac_b.sta, carnac_s.sta)),
        Decoy("island site", (S["island"].sta,)),
        Decoy("authorised, not yet in service", (S["authorised"].sta,)),
        Decoy("four sectors, uneven spacing", (S["four_sectors"].sta,)),
        Decoy("retiring technology on 2 of 3 sectors", (), (f"{S['rad004'].sta}:UMTS900",)),
    ]
    return stations, expected, decoys


def assign_ids(stations: list[Station]) -> None:
    """Deterministic ids from the fixture number: support 9_000_000+n, antennas n*100+i,
    emitters n*1000+j (+500 for the second operator of a shared number), bands n*10000+k."""
    seen: dict[int, int] = {}
    for s in stations:
        rank = seen.get(s.n, 0)
        seen[s.n] = rank + 1
        s.sup_id = 9_000_000 + s.n * 10 + rank
        e_no = s.n * 1000 + rank * 200
        b_no = s.n * 10000 + rank * 2000
        for i, a in enumerate(s.antennas, start=1):
            a.aer_id = (s.n * 100 + i) * 10 + rank
            for e in a.emitters:
                e_no += 1
                e.emr_id = e_no
                e.ban_ids = []
                for _ in e.blocks:
                    b_no += 1
                    e.ban_ids.append(b_no)
