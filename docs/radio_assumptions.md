# Radio assumptions

Every assumption the radio model or the checks make that the ANFR data does not state outright.

- **Status:** each assumption is marked *verified* (checked against the data or a reference), *to verify* (the user should confirm it) or *convention* (our choice).
- **Ownership:** Claude writes these entries. The user reviews them, and corrects any that are wrong.

## Model (M1)

### A1. What counts as a mobile cell (*convention*)
An emitter is a mobile cell when its system label is a public mobile network system: GSM, UMTS, LTE or 5G NR in the operators' bands. The mapping is in `dbt/seeds/system_map.csv` (`is_mobile`).

| Kind of system | Examples | Treatment |
|---|---|---|
| Public mobile, experimental | `5G NR 1400 Expe`, `5G NR 3800-4200 Expe`, `5G NR 26 GHz Expe` | Mobile, flagged `is_experimental`, and left out of inter-site distances. |
| Private or professional networks | `LTE 700 P`, `LTE 2600 P`, BLR, GSM-R, PMR, TETRA | Not mobile. |
| Microwave links | `FH`, `FH ABI` | Transmission, not mobile. |
| Invalid labels | empty label, `0` | `UNKNOWN`. |

### A2. Antenna roles (*verified* on Bouygues Bretagne, 2026-10-31)
The role is derived from the antenna type (`TAE_ID`), the directional flag, and the systems the antenna carries.

| Role | Rule | Bouygues Bretagne |
|---|---|---|
| `fh_dish` | TAE 17 (parabolic), or carries FH and no mobile system | 2,682 |
| `indoor` | TAE 51 (globe-plafonnier), 59 (indoor mobile antenna), 60 (radiating cable) | 28 |
| `omni` | not directional (`AER_FG_RAYON = N`, or blank with no azimuth) | 5 |
| `aas` | TAE 79, steerable-beam antenna (NR 3500 massive MIMO) | 1,532 |
| `panel_aas` | TAE 80, all-in-one panel + steerable beam | 305 |
| `panel` | any other directional antenna carrying a mobile system (mostly TAE 16 "Panneau") | 4,424 |
| `other` | directional, carrying no mobile and no FH system | 1 |

The 8,977 antennas reconcile with the M0 prototype count.

### A3. Sector clustering (*convention*, measured: see decision D009)
- **Which antennas:** the directional mobile antennas of one station (roles `panel`, `aas`, `panel_aas`).
- **Rule:** antennas are grouped into sectors by azimuth with single linkage. A new sector starts where the gap to the previous azimuth exceeds **15°**, and the last group joins the first across north.
- **Why it works:** a sector is usually one multiband panel plus one NR 3500 AAS. The AAS is within 5° of its panel in 99.9% of sectors.
- **Limitation:** a chain of small gaps can merge two real sectors. The sector's `azimuth_spread_deg` shows it, and no cap is applied.

### A4. Cell status (*convention*)
- **`radiating`:** `EMR_DT_SERVICE` is set and not after the extract date.
- **`authorised`:** no in-service date, or a date in the future.
- **Implausible dates** (year 0025, or later than the extract) are kept as given. They are DAT check findings, not a separate status.

### A5. Sharing type (*convention*, to verify against ARCEP)
- **`pooled_carrier`:** a DL or TDD block declared identically (same edges) by at least two operators on the same support. This detects the 4-operator New Deal / DCC carriers (LTE 800 793.5–813.5 / 834.5–854.5 and LTE 700 705.5–725.5 / 760.5–780.5) from the data alone.
- **`shared_antenna`:** otherwise, if the physical antenna (`AER_ID`) is declared by at least two operators (e.g. the Crozon RAN sharing between Bouygues and SFR).
- **`own`:** otherwise.
- **Per Q4:** pooled and shared cells count as each operator's own cells, tagged with the sharing type.
- **Source:** ARCEP's page on infrastructure sharing confirms the mechanism: more than 3,900 sites are mutualised by the four operators, with frequency pooling (MOCN). ARCEP does not publish the pooled carriers' edges, so `licensed_bands.csv` uses the edges observed in ANFR.

### A6. Band and direction inference (*verified* against TS 36.101 / 38.101)
- ANFR has no UL/DL flag, so the direction is inferred from where a block falls in the 3GPP band.
  - The band edges are in `dbt/seeds/band_3gpp.csv`, with their source.
  - The band implied by the system label is tried first, then the other bands.
  - Edges get 0.2 MHz of slack, because UMTS blocks are declared on a 0.1 MHz offset raster.
- **FDD pairing:** a UL and a DL block of one emitter, with the same width, whose start frequencies differ by the duplex spacing. That spacing is −41 MHz for B20, where UL is above DL.
- **Verified:** the 1900–1920 MHz blocks under `UMTS 2100` are band B33 (TDD), the former UMTS TDD licences. On the ARCEP allocation chart, Orange (1910–1915) and SFR (1915–1920) appear only until 20/08/2021, and Bouygues (1900–1905) until 11/12/2022. The declarations still present in 2026 are stale (see `docs/specs/licensed_bands.md`, Result).

### A7. Site role (*convention*)
The first rule that applies wins:

1. **`fh_only`:** no mobile cell and at least one FH dish.
2. **`no_mobile`:** no mobile cell and no FH dish.
3. **`indoor_underground`:** any of:
   - support nature 8 (inside a gallery), 9 (underground) or 10 (tunnel);
   - a negative support or antenna height;
   - all mobile cells on indoor antennas.
4. **`island`:** commune in `dbt/seeds/island_communes.csv`.
5. **`macro`:** everything else.

**To verify:** the island list. It covers the small metropolitan islands without a fixed link: Ouessant, Molène, Sein, Batz, Bréhat, Groix, Belle-Île (4 communes), Houat, Hœdic, Île-aux-Moines, Île-d'Arz, Yeu and Aix. Corsica is not an island site for this purpose. Islands with a bridge (Ré, Oléron, Noirmoutier) are not in the list.

### A8. Environment (*convention*)
The INSEE 7-level commune density grid (method 2025, geography 2026) is grouped into four environments for the propagation models:

| INSEE level | Label | Environment |
|---|---|---|
| 1 | Grands centres urbains | `dense_urban` |
| 2 | Centres urbains intermédiaires | `urban` |
| 3 | Ceintures urbaines | `suburban` |
| 4 | Petites villes | `suburban` |
| 5 | Bourgs ruraux | `rural` |
| 6 | Rural à habitat dispersé | `rural` |
| 7 | Rural à habitat très dispersé | `rural` |

- **Granularity:** the environment applies to the whole commune, so a rural site in a large commune can be labelled urban. Filosofi 200 m tiles (RAD_007, later) refine this where it matters.
- **Codes that need translating:** ANFR uses Paris, Lyon and Marseille arrondissement codes, and the codes of former communes. These go through `commune_passage.csv`, built from the INSEE COG 2026.

### A9. Coordinates (*verified*)
- ANFR coordinates are degrees-minutes-seconds with integer seconds: ±15 m north–south, ±11 m east–west at 45°N, so a support can be off by up to about 30 m.
- Distances use Lambert-93 (EPSG:2154), metropolitan France only.
- Supports closer than 50 m share a `location_id`.
