# Radio primer

Written by Souhail (brief §15). Each milestone adds a chapter.

For each chapter, Claude provides:

- the outline;
- the questions the chapter should answer;
- the numbers from our data;
- references.

Then Claude reviews the text.

---

## Chapter 1: Sites, sectors and bands (M1) (to write)

**Goal:** explain, to a data engineer with no radio background, why the model has sites, sectors and cells, and why the band of a cell matters. About 2–3 pages.

### 1.1 From a mast to a cell
Questions to answer:
- What is a site, a sector and a cell? Why do operators split a site into (usually) three sectors?
- Why is a sector usually one multiband panel? What does an NR 3500 AAS (massive MIMO) add next to it?
- Why is azimuth the parameter everything else depends on in ANFR data? Tilt and power are not public.

From our data (2026-10-31, the four operators, metropole):

| Fact | Value |
|---|---|
| Stations with sectors | 133,820 |
| Stations with 3 sectors | 78.2% |
| Stations with 2 sectors | 17.7% |
| Stations with 1 sector | 2.9% |
| NR 3500 AAS within 5° of its panel | 99.9% of sectors |

The tri-sector site in Finistère `0292750008` points at 40°, 140° and 290°. The gaps are 100°, 150° and 110°, not 3 × 120°. Explain why real sites are rarely regular: roads, coverage targets, the terrain.

### 1.2 Bands: coverage versus capacity
Questions to answer:
- Why do 700 and 800 MHz reach further and penetrate buildings better than 2600 MHz and 3500 MHz? Free-space loss grows with 20·log10(f), and diffraction and building penetration also depend on frequency.
- Why do the inter-site distances in our data barely change between layers? Operators reuse the same masts for every band. Coverage is set by the low bands, and the high bands add capacity where the masts already are.
- FDD versus TDD: duplex spacing, why B20 has its uplink above its downlink, and why 3500 MHz is TDD.

From our data, the median distance to the nearest site of the same operator and layer:

| Environment | LTE 800 | NR 3500 |
|---|---|---|
| Dense urban | ~550 m | ~600 m |
| Urban | ~1.1 km | ~1.2 km |
| Suburban | ~1.6 km | ~1.8 km |
| Rural | ~3.0 km | ~3.7 km |

### 1.3 Sharing
Questions to answer:
- **RAN sharing:** for example, the Bouygues–SFR agreement covering lower-density areas. It explains why 57.7% of Bouygues cells are on antennas shared with SFR.
- **New Deal mobile:** 4-operator pooled sites and carriers. They are LTE 700 and LTE 800 blocks declared by all four operators on about 7,000 sites. Free declares them but never puts them in service.
- Why does a quality tool need to know about sharing? Explain using the RAD_001 false positives.

### References
- 3GPP TS 36.101 (LTE bands, Table 5.5-1) and TS 38.101-1 (NR bands, Table 5.2-1).
- ARCEP, the mobile frequency band pages, and the New Deal mobile page.
- Holma & Toskala, *LTE for UMTS*: the chapters on radio network planning.
- `docs/radio_assumptions.md` A2–A5: how the model encodes all of this.

---

## Chapter 2: Why each check matters (M2) (to write)

**Goal:** for each M2 check, explain to a radio engineer in a hurry what the anomaly means on the network, and to a data engineer why it can't simply be "fixed in the data". About 3–4 pages, one short section per family.

### 2.1 What a planning referential is for
Questions to answer:
- What does a radio engineer do with a site database? Think of coverage predictions, neighbour planning, interference studies and frequency planning.
- Which of those break when an azimuth, a height, a position or a block is wrong?
- Why is a false positive costly? An engineer checks it in the field or in Cartoradio. The fixtures' decoys and the precision table (`output/checks_quality.md`) exist for that reason.

### 2.2 Data foundations (DAT_001–007)
- Why does a missing azimuth or a wrong height matter more than a missing address?
- Integer DMS seconds put every site within ±30 m: why is 50 m the right buffer for DAT_005, and what does a lat/lon swap look like on a map?
- What is a "phantom cell" (DAT_006), and why does it distort interference studies?

### 2.3 Frequencies and licences (RAD_001, RAD_002, RAD_015)
- What is a licence block, as opposed to a channel? Why does ANFR declare blocks, and what does FDD pairing (duplex spacing) tell you?
- **The 2025 reassignment:** what changed at 900 MHz on 08/02/2025? Why are about 47,000 sites still declared on the old edges, and what would an engineer do with RAD_015 rather than RAD_001?
- What is a pooled four-operator carrier (New Deal / DCC), and why is it not an unlicensed block?

From our data (2026-10-31):

| Check | Hits |
|---|---|
| RAD_001 | 385 cells |
| RAD_002 | 796 cells |
| RAD_015 | 52,492 sites |

### 2.4 Sector and layer consistency (RAD_003, RAD_004, RAD_009)
- Why is a 40° gap between two sectors an anomaly, while 90/90/180 is a corridor design?
- A layer missing on one sector: a missing record, or a deliberate choice? How does the list of retiring technologies change the answer?
- Why does the NR 3500 AAS normally sit on its panel's azimuth, what does a 10° or 20° offset suggest, and what is an NSA anchor?

### 2.5 Transmission (RAD_012)
- What is a microwave backhaul link, and why must both ends point at each other?
- **Hop length:** why do rain fade and frequency cap it, with 80 GHz at a few km and 6 GHz at tens of km? See ITU-R P.530.
- Why is an FH link an independent witness of a site's position and azimuth? It will feed the M3 correction proposals.

### References
- ITU-R P.530 (terrestrial line-of-sight link design), P.837 (rain rates).
- ECC/ERC recommendations per FH band (`dbt/seeds/fh_band_family.csv`).
- 3GPP TS 36.101 / 38.101-1 (bands, duplex spacing), TS 37.340 (EN-DC).
- ARCEP: holdings and allocation chart (`dbt/seeds/licensed_bands.csv`); New Deal mobile.
