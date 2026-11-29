# Data dictionary — ANFR raw layer

*Source:* ANFR, *Données sur les installations radioélectriques de plus de 5 watts*,
data.gouv.fr dataset [`551d4ff3c751df55da0cd89f`](https://www.data.gouv.fr/datasets/551d4ff3c751df55da0cd89f),
Licence Ouverte 2.0. Column meanings come from ANFR's
[*Description des tables*](https://static.data.gouv.fr/resources/donnees-sur-les-installations-radioelectriques-de-plus-de-5-watts-1/20190904-044845/2019-08-description-des-tables.pdf)
(2019-08).

*Measured on the release of **2026-10-31** (national, all operators) unless stated otherwise.* The 2026-09-30 release is also loaded.

---

## 1. Releases

**Release id = extract date in the file name.** `20261031-export-etalab-data.zip` is release `2026-10-31`, although data.gouv titles it "novembre 2026" and published it on 2026-11-06.

A release consists of two zips:

| Zip | Files | Size |
|---|---|---|
| data | `SUP_SUPPORT`, `SUP_STATION`, `SUP_ANTENNE`, `SUP_EMETTEUR`, `SUP_BANDE` | ~65 MB (376 MB unzipped) |
| ref | `SUP_NATURE`, `SUP_EXPLOITANT`, `SUP_PROPRIETAIRE`, `SUP_TYPE_ANTENNE` | ~5 kB |

There is **no lookup table of systems**: `EMR_LB_SYSTEME` is a free label (§4.4).

### History available on data.gouv.fr (2026-11-28)

**Standard-named releases** (`YYYYMMDD-export-etalab-{data,ref}[-1[-]].zip`), resolved by `radioref-qod releases`:
- 93 releases from **2018-08-31** to **2026-10-31**; 91 are complete.
  - 2018-08-31 has only one combined zip.
  - 2021-01-07 has no reference zip.
- **13 months have no complete standard-named release:** 2018-08, 2019-07, 2019-09, 2019-12, 2020-02, 2020-03, 2020-11, 2021-04, 2021-07, 2023-01, 2023-02, 2024-08, 2024-09.
  - Some are published under irregular names, e.g. `tables-supports-antennes-emetteurs-bandes-fevrier-2023.zip`.
- **Extract dates are irregular:**
  - 33 releases are not dated at month end (e.g. 2019-05-29, 2021-12-23);
  - one month has two extracts (2019-08-01 and 2019-08-30).
  - **Diffs must compare consecutive releases, not calendar months.**

**Irregular names (97 zips, back to 2015-04):**
- naming styles: `*_DATA.zip`, `DDMMYYYY_*`, French month names, `Export_Etalab_*`;
- some titles don't match the file (`20180228_Export_Etalab_Ref.zip` is titled as a data zip);
- they are listed by `radioref-qod releases --unresolved` and not loaded automatically.

**Schema versions:**
- The ANFR description dates the current layout to **2019-08**: `SUP_ANTENNE.SUP_ID` and `SUP_EMETTEUR.EMR_DT_SERVICE` were added then.
- The loader refuses any file whose header differs from `sql/schema/003_raw.sql`, so older releases fail loudly rather than load wrongly.
- Backfill (M5) must either map the older layout or start at 2019-08.

### Archive and load
- `scripts/fetch_release.sh` writes `data/archive/<release_id>/` with:
  - `data.zip` and `ref.zip`, checked against data.gouv's SHA-1;
  - `release.json` (source metadata);
  - `SHA256SUMS`.
- `scripts/load_release.sh` loads **one partition per table and release**, in one transaction:
  - the row count is asserted against the file's line count;
  - any failure rolls the whole release back;
  - a reload with identical checksums is skipped.
- `meta.release` records the checksums, row counts and source metadata.

**Load time:** 5–6 s per release. **Raw size:** ~650 MB per release (no indexes).

---

## 2. File format

| Property | Value |
|---|---|
| Encoding | **UTF-8** (all files decode strictly; not latin-1) |
| Delimiter | `;` |
| Line ending | CRLF |
| Header | yes, upper-case column names |
| Quoting | **none**: double quotes are literal characters in addresses (`BOULEVARD DE L"EUROPE`, `"LA BOISNIÈRE" - …`), so files are loaded with `COPY … FORMAT text`, not CSV |
| Null | empty field |
| Decimal separator | comma (`150,4`, `28,6`) |
| Dates | `dd/mm/yyyy` |
| Blank values | `AER_FG_RAYON` contains a single space `' '` on 125 antennas, which is not NULL |

The raw layer keeps every value as delivered (TEXT). Parsing happens in the dbt staging models (M1).

---

## 3. Entities and keys

```
SUP_EXPLOITANT (adm_id) ◄── SUP_STATION (sta_nm_anfr) ──► SUP_SUPPORT (sup_id, sta_nm_anfr) ──► SUP_NATURE, SUP_PROPRIETAIRE
                                  │
                                  ▼
                         SUP_ANTENNE (sta_nm_anfr, aer_id) ──► SUP_TYPE_ANTENNE
                                  │      (sup_id → its support)
                                  ▼
                         SUP_EMETTEUR (emr_id) — joined on (sta_nm_anfr, aer_id)
                                  │
                                  ▼
                         SUP_BANDE (ban_id) — joined on emr_id
```

| Table | Key within a release | Notes |
|---|---|---|
| `sup_station` | `sta_nm_anfr` | Unique: 198,174 stations. |
| `sup_support` | (`sup_id`, `sta_nm_anfr`) | One row per support × station; 99,073 supports. **2 exact duplicate rows** (§6). |
| `sup_antenne` | (`sta_nm_anfr`, `aer_id`) | **`aer_id` alone is not unique**: 553,817 distinct values for 674,802 rows. A physical antenna shared by operators appears once per station, with identical attributes. |
| `sup_emetteur` | `emr_id` | Joined to its antenna on **(`sta_nm_anfr`, `aer_id`)**. Joining on `aer_id` alone crosses station boundaries. |
| `sup_bande` | `ban_id` | Joined to its emitter on `emr_id`. |

### Station id structure
`STA_NM_ANFR` (10 characters) = **département (3) + declarant code (3) + sequence (4)**. For example, `0222750311` = département 022, declarant 275, station 0311.
- The middle part equals `STA_NM_USER` on 100% of rows.
- Declarant codes of the mobile operators: **Bouygues Telecom 275, SFR 270, Orange 229, Free Mobile 099**.
- For these four operators, the département prefix **always** matches the support's `COM_CD_INSEE` département (0 mismatches). Overseas codes are 3 digits (`971`…).
  - For other operators, 2,325 stations differ.
  - This makes "ID département ≠ commune département" a free location-consistency check for mobile operators.

---

## 4. Columns

The null and distinct counts below cover all operators for release 2026-10-31. Under each table:
- **Raw format** is how the value is delivered;
- **Staging parse (M1)** is what the dbt staging model will do.

### 4.1 `SUP_SUPPORT` — supports (199,290 rows, one per support × station)

| Column | Meaning | Raw format | Nulls | Staging parse (M1) and notes |
|---|---|---|---|---|
| `SUP_ID` | Support id | integer as text | 0 | Physical site across operators (≈ shared pylon/rooftop). |
| `STA_NM_ANFR` | Station id | 10 digits | 0 | See §3. |
| `NAT_ID` | Support nature | id → `SUP_NATURE` | 0 | Underground/indoor: 8 *Intérieur galerie*, 9 *Intérieur sous-terrain*, 10 *Tunnel*. |
| `COR_NB_DG_LAT`, `COR_NB_MN_LAT`, `COR_NB_SC_LAT`, `COR_CD_NS_LAT` | Latitude, WGS84 DMS | **integer** degrees/minutes/seconds + `N`/`S` | 0 | Decimal degrees with sign. Integer seconds: resolution 1″ ≈ 31 m N–S, i.e. ±15 m if ANFR rounds, up to 31 m if it truncates (unknown). One value of seconds = 60 nationally. |
| `COR_NB_DG_LON`, `COR_NB_MN_LON`, `COR_NB_SC_LON`, `COR_CD_EW_LON` | Longitude, WGS84 DMS | idem + `E`/`W` | 0 | 1″ ≈ 21 m E–W at 48°N. Bretagne is entirely `W`; `S` and `W` are normal overseas. |
| `SUP_NM_HAUT` | Support height (m) | decimal comma | 34 | numeric. `0` on underground supports. |
| `TPO_ID` | Support owner | id → `SUP_PROPRIETAIRE` | 725 | Towercos: Hivory, Cellnex, Phoenix, TDF, ATC, Totem… |
| `ADR_LB_LIEU`, `ADR_LB_ADD1`, `ADR_LB_ADD2`, `ADR_LB_ADD3` | Address lines | free text, literal quotes | 41% / 13% / 72% / 98% | Display only. Untrusted free text: never interpreted as instructions (agent, M6). |
| `ADR_NM_CP` | Postcode | 4–5 characters | 0 | 12 have 4 characters (leading zero dropped, e.g. `1230` for `01230`). |
| `COM_CD_INSEE` | INSEE commune code | 5 characters (`2A`/`2B` for Corsica) | 0 | Join key for the INSEE density grid; COG vintage to check. |

### 4.2 `SUP_STATION` — stations (198,174 rows)

| Column | Meaning | Raw format | Nulls | Staging parse (M1) and notes |
|---|---|---|---|---|
| `STA_NM_ANFR` | Station id | 10 digits | 0 | One station = one operator on one support (≈ operator site). |
| `ADM_ID` | Operator | id → `SUP_EXPLOITANT` | 0 | **Bouygues Telecom 6, Orange 23, SFR 137, Free Mobile 240.** |
| `DEM_NM_COMSIS` | Cartoradio id | integer | 0 | Unique; used for deep links to Cartoradio in reports. |
| `DTE_IMPLANTATION` | ANFR agreement date at installation | `dd/mm/yyyy` | 0 | date. |
| `DTE_MODIF` | ANFR agreement date of the last technical change | `dd/mm/yyyy` | 26.7% | date. Used by DAT_006 (stale authorisations). |
| `DTE_EN_SERVICE` | In-service date of the first emitter | `dd/mm/yyyy` | 4.5% | date. Earlier than `DTE_IMPLANTATION` on 2,671 Bouygues stations: probably re-authorisations, not an error. |
| `STA_NM_USER` | Declarant code | 3 digits | 0 | Equals digits 4–6 of `STA_NM_ANFR` (§3). |

### 4.3 `SUP_ANTENNE` — antennas (674,802 rows)

| Column | Meaning | Raw format | Nulls | Staging parse (M1) and notes |
|---|---|---|---|---|
| `STA_NM_ANFR` | Station id | 10 digits | 0 | Part of the key. |
| `AER_ID` | Antenna id | integer as text | 0 | **Physical antenna**, shared across stations under RAN sharing (§3). |
| `TAE_ID` | Antenna type | id → `SUP_TYPE_ANTENNE` | 0 | Mobile: 16 *Panneau*, 79 *faisceaux orientables* (NR 3500 AAS), 80 *Tout en 1*. FH: 17 *parabolique*. Indoor: 51, 59, 60. |
| `AER_NB_DIMENSION` | Antenna dimension (m) | decimal comma | 697 | numeric. Mobile panels 2.6–2.8 m, FH dishes 0.3/0.6/0.9 m, AAS ~0.7 m. |
| `AER_FG_RAYON` | Radiation | `D` directional / `N` omni / `' '` | 0 (125 blank) | Blank → unknown. |
| `AER_NB_AZIMUT` | Azimuth (°) for directional antennas | integer as text | 4.8% | integer. `360` occurs 68 times (→ 0, DAT_004). Integer degrees only. |
| `AER_NB_ALT_BAS` | Antenna height above ground on its support (m) | decimal comma, **can be negative** | 178 | numeric. The name suggests the antenna's *bottom*; centre ≈ value + dimension/2 (assumption). Negative values (10,721) are underground supports. |
| `SUP_ID` | Support the antenna is attached to | integer as text | 0 | 37 antennas point to a support their station doesn't use (DAT_003). |

### 4.4 `SUP_EMETTEUR` — emitters (2,464,000 rows)

| Column | Meaning | Raw format | Nulls | Staging parse (M1) and notes |
|---|---|---|---|---|
| `EMR_ID` | Emitter id | integer as text | 0 | Unique. **Cell = emitter** in the radio model. |
| `EMR_LB_SYSTEME` | System label | free text | 16 | Mapped through `system_map` (technology, band, duplex, is_mobile). 66 distinct values, listed below. |
| `STA_NM_ANFR` | Station id | 10 digits | 0 | 2 emitters point to a station that doesn't exist (DAT_003). |
| `AER_ID` | Antenna carrying the emitter | integer as text | 0 | Join on (`STA_NM_ANFR`, `AER_ID`). 836 emitters have no matching antenna (DAT_003). |
| `EMR_DT_SERVICE` | In-service date | `dd/mm/yyyy` | **8.8%** (216,227) | date. **Null = authorised, not yet on air.** 231 Bouygues emitters in Bretagne gained a date between the two releases. Radio model status: `radiating` / `authorised`. |

**System labels (66).** Count is for all operators; the count in brackets is for the four mobile operators.
- **Mobile:**
  - LTE: LTE 1800 311,476 (302,291) · LTE 700 311,144 (307,874) · LTE 800 305,277 (297,102) · LTE 2100 239,016 (230,908) · LTE 2600 230,096 (222,165) · LTE 900 80,378 (79,272)
  - 2G/3G: UMTS 900 285,495 (275,924) · GSM 900 117,778 (111,890) · UMTS 2100 23,916 (17,054) · GSM 1800 1,224 (1,149)
  - 5G NR: 5G NR 3500 164,242 (161,404) · 5G NR 2100 123,962 (123,962) · 5G NR 700 123,111 (121,942)
  - Experimental: 5G NR 1400 Expe 17 (17) · 5G NR 3800-4200 Expe 8 (6) · 5G NR 26 GHz Expe 1 (1)
- **Transmission:** FH 92,173 (65,254) · FH ABI 255.
- **Private and fixed wireless:** LTE 2600 P 1,071 · LTE 700 P 723 (private LTE) · BLR LTE 3500 155 (6) · BLR 3 GHZ 36 · BLR 26 GHZ 32.
- **Other services:**
  - Professional radio: PMR 14,517 · TETRA 901 · TETRAPOL 1 · GSM R 7,834 (railway)
  - Broadcast: FM 10,902 · RDF DVB-T 10,352 · RDF T-DAB 1,114 · 5G Broadcast Expe 21 · RDF AM 15 · RDF TV-AN 1
  - Communications: COM TER 3,367 · COM MAR 874 · COM AERTER 118 · COM AER 1
  - Paging and telemetry: RMU-POCSAG 375 · TELEM 242 · TELECD 69 · TELECD/TELEM 3 · TELEM/TELECD 2
  - Emission/reception: EM/REC 246 · EM 17 · REC 101
  - Satellite: SAT 231 · SAT NGEO 202 · SAT GEO 165
  - Navigation and positioning: AIS 213 · AIS/GPS 1 · GPS D 22 · GPS 9 · ADS-B 9 · DME 1 · VOR-C 1 · GONIO 117
  - Radar and science: RDR MTO 87 · RDR 50 · RDR PFL 40 · RDR COT 27 · RADIOASTRO 50 · RS 43
  - Miscellaneous: ANM 48 · TROPO 3 · ANA 1
- **Invalid:** empty label 16 · `0` 3.

### 4.5 `SUP_BANDE` — frequency blocks (4,734,030 rows)

| Column | Meaning | Raw format | Nulls | Staging parse (M1) and notes |
|---|---|---|---|---|
| `STA_NM_ANFR` | Station id | 10 digits | 0 | Redundant with the emitter's station. |
| `BAN_ID` | Block id | integer as text | 0 | Unique. |
| `EMR_ID` | Emitter id | integer as text | 0 | 17 blocks have no emitter (DAT_003). |
| `BAN_NB_F_DEB` | Block start | decimal comma | 4,702 | numeric, then × unit → MHz. |
| `BAN_NB_F_FIN` | Block end | decimal comma | 4,702 | idem. |
| `BAN_FG_UNITE` | Unit | `K` kHz, `M` MHz, `G` GHz | 4,702 | Mobile systems in kHz exist (2 NR 3500 rows): RAD_002. |

**Semantics** (verified on Bouygues in Bretagne):
- **No UL/DL flag.** An FDD carrier is two rows in arbitrary order; TDD is one row. UL/DL is inferred by matching to the 3GPP band (`band_3gpp`, M1).
- **The values are licence blocks, not carriers.** For example, Bouygues LTE 1800 is 1765–1785 / 1860–1880 MHz, its whole 2×20 MHz holding.
- 4-operator **pooled carriers** appear under every partner operator: LTE 800 793.5–813.5 / 834.5–854.5, LTE 700 705.5–725.5 / 760.5–780.5.
- Microwave (FH) blocks are in GHz.

### 4.6 Reference tables

| Table | Rows | Notes |
|---|---|---|
| `SUP_NATURE` (`NAT_ID`, `NAT_LB_NOM`) | 38 | `999999999` = *Support non décrit*; `51` = `XXX`. |
| `SUP_EXPLOITANT` (`ADM_ID`, `ADM_LB_NOM`) | 189 (188 on 2026-09-30) | Mobile operators: 6, 23, 137, 240. Overseas: Digicel, Free Caraïbes, SPM Telecom… |
| `SUP_PROPRIETAIRE` (`TPO_ID`, `TPO_LB`) | 84 | Includes operators' own tower companies. |
| `SUP_TYPE_ANTENNE` (`TAE_ID`, `TAE_LB`) | 83 | Labels are **not unique**: *Cierge/Perche* is both 18 and 34. `999999999` = "issu de reprise des données électroniques". |

Reference tables are loaded per release because they change (one operator added between the two releases).

---

## 5. Radio parameters: what ANFR provides and what it doesn't

**Provided:**
- support position (±15–30 m), nature, height, owner and commune;
- operator;
- antenna type (coarse category), dimension, directional flag, **azimuth** (integer °), height above ground;
- system (technology + band, free label);
- in-service date;
- frequency blocks;
- authorisation dates;
- Cartoradio id.

**Not provided:**
- mechanical/electrical **tilt**;
- transmit **power/EIRP**;
- antenna gain, beamwidth, model or manufacturer;
- **PCI**/PSC/BSIC, cell id (ECGI/NCI), TAC;
- EARFCN/ARFCN and **carrier bandwidth** (only blocks), number of carriers;
- MIMO/AAS configuration, TDD pattern;
- **ground altitude** of the site;
- real **neighbour relations**;
- traffic and KPIs;
- **UL/DL direction** of band rows;
- which operator hosts a shared RAN (only partly inferable from shared `AER_ID`).

**What follows from that:**
- Azimuth, height, position and technology/band are the radio core.
- Coverage footprints are plausibility envelopes driven by assumptions (`docs/radio_assumptions.md`, M4).
- No overshooting verdict is possible without tilt.
- No PCI or neighbour-plan checks can be done.
- Heights are above ground, not above sea level.

---

## 6. Raw-level findings so far

These are reported by the dbt source tests (`make dbt-build`) or found during profiling. They will become QoD checks.

| Finding | 2026-10-31 | Owner |
|---|---|---|
| Exact duplicate `SUP_SUPPORT` rows (same support, same station, identical values): a TOWERCAST tunnel site in Marseille, present in both releases, and an SFR rooftop in Moselle, new in 2026-10-31 | 2 pairs | DAT_002 (dbt warn; staging deduplicates) |
| Emitters without a system label: all "Direction Des Routes", 35–40 MHz, never in service | 16 | DAT_001 (dbt warn) |
| Emitter without antenna on (`STA_NM_ANFR`, `AER_ID`) | 836 | DAT_003 |
| Antenna without station / emitter without station / block without emitter / station without support | 37 / 2 / 17 / 1 | DAT_003 |
| Antenna attached to a support its station doesn't use | 37 | DAT_003 |
| Blocks without frequencies | 4,702 | DAT_001 |
| Azimuth = 360 | 68 | DAT_004 |
| DMS seconds = 60 | 1 | DAT_004 |
| Negative antenna heights (underground supports, not errors) | 10,721 | DAT_004 must exclude `NAT_ID` 8/9/10 |
| Antenna type label not unique (*Cierge/Perche* = 18 and 34) | 1 | Model note (map by id, not label) |

## 7. The radio model (`ref.*`, M1)

Built by dbt from `raw` in two layers:

- **`staging`:** typed and deduplicated, all operators.
- **`ref`:** the four mobile operators, metropolitan France.

Every table has `release_id` (D007). The assumptions behind each rule are in [radio_assumptions.md](radio_assumptions.md).

| Table | One row per | Key | Main columns | Rows on 2026-10-31 |
|---|---|---|---|---|
| `ref.site` | operator site = station | `(release_id, sta_nm_anfr)` | operator, main `sup_id`, `site_role`, `environment`, sector / cell counts, `geom_2154` | 136,132 |
| `ref.physical_site` | support carrying mobile antennas | `(release_id, sup_id)` | operators present, `location_id` (supports < 50 m apart) | 70,483 |
| `ref.antenna` | antenna record of a station | `(release_id, sta_nm_anfr, aer_id)` | `antenna_role`, azimuth, height, type, systems carried | 581,781 |
| `ref.physical_antenna` | `AER_ID` | `(release_id, aer_id)` | operators sharing it, `is_shared` | 462,977 |
| `ref.sector` | azimuth cluster of a station | `(release_id, sector_id)` | `sector_no`, azimuth, spread, `has_aas`, `aas_offset_deg` | 372,222 |
| `ref.cell` | mobile emitter | `(release_id, cell_id = emr_id)` | layer, status, `sector_id`, `sharing_type`, DL MHz | 2,234,604 |
| `ref.carrier_block` | frequency block of a cell | `(release_id, ban_id)` | MHz, 3GPP band, UL / DL / TDD, FDD pair, `match_status` | 4,374,578 |
| `ref.site_environment` | site | `(release_id, sta_nm_anfr)` | INSEE density level (1–7), environment | 136,132 |
| `ref.site_config` | site with radiating sectorised cells | `(release_id, sta_nm_anfr)` | `config` (`LTE800:3 \| NR3500:3`), min / max sectors per layer | 127,721 |
| `ref.inter_site_distance` | macro site × radiating layer | `(release_id, sta_nm_anfr, layer)` | distance to the 3 nearest same-operator sites on that layer | 706,957 |
| `ref.inter_site_distance_summary` | operator × layer × environment | | p10 / p50 / p90 / p99 of the nearest distance | |
| `ref.licensed_band` | licensed block (ARCEP, compiled by hand) | | see [specs/licensed_bands.md](specs/licensed_bands.md) | 104 |

Seeds (schema `seeds`):

| Seed | Content |
|---|---|
| `system_map` | system label → technology, band, family |
| `band_3gpp` | 3GPP band edges and duplex |
| `insee_density_grid` | INSEE density grid |
| `commune_passage` | old commune codes → current commune |
| `island_communes` | small islands without a fixed link |
| `licensed_bands` | licensed blocks from ARCEP (`scripts/build_licensed_bands.py`) |

## 8. Checks and reference geography (`qod.*`, `geo.*`, M2)

| Table | Key | Content |
|---|---|---|
| `qod.check_def` | `check_id` | One row per check, from its header: family, dimension, severity, French title, description and radio impact, entity, file, SHA-256 |
| `qod.run` | `run_id` | One run of the runner for one release: status (`ok`, `partial`, `failed`), commit, arguments |
| `qod.check_run` | (`run_id`, `check_id`) | Outcome of one check: `ok` or `error`, number of results and of waived results, duration, error text |
| `qod.result` | (`run_id`, `check_id`, `entity_type`, `entity_key`) | One finding, with its `fingerprint` and `details` (jsonb), plus `exception_id` if waived |
| `qod.exception` | `exception_id` | Waived finding, by `fingerprint`: reason, author, `valid_until` |
| `ref.fh_link` | (`release_id`, `sta_nm_anfr`, `aer_id`) | One row per FH dish: its far end, `length_m`, bearing errors at both ends, `band_match`, `link_band_families`, `is_paired` |
| `geo.commune` | `com_code` | Commune contours COG 2026 (Etalab 5 m, from IGN ADMIN EXPRESS COG), including the Paris, Lyon and Marseille arrondissements; `geom_2154` for metropolitan France |

Seed `fh_band_family`: the FH band families (6 GHz … E-band), with their frequency range, plausible maximum hop and ECC/ERC reference.

Row counts on 2026-10-31:
- `ref.fh_link`: 63,179 dishes (Orange declares none);
- `geo.commune`: 35,014 contours.
