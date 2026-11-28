# Brief review — RadioRef QoD

*Review of `PROJECT_BRIEF.md` against the real ANFR data, done 2026-11-28 before any code was written.*
*Data inspected: ANFR "installations radioélectriques > 5 W", extract of **2026-10-31** (published 2026-11-06 as "novembre 2026"), plus the 2026-09-30 extract for diffing. Scope: Bouygues Telecom in Bretagne, with national profiling where it changes the conclusion.*

> **Updated after your answers (2026-11-28):**
> - No fixed deadline, and exams are not a constraint.
> - Keep dbt, Airflow and Metabase where they add value.
> - Running checks nationally on all four operators is approved.
>
> So the review no longer recommends cuts. It recommends **sequencing** (A9, (d)) and **precise roles for each tool** ((b) #6).

---

## TL;DR

1. **The brief's mental model of the ANFR data is wrong in ways that matter.**
   - **An ANFR "antenne" is already a multiband panel.** One `AER_ID` carries up to 8 systems (GSM 900 … LTE 2600, NR 2100). So "cell linking" is trivial: cell = émetteur. RAD_005 as written has almost nothing to find.
   - **`AER_ID` is not unique.** 83k physical antennas are shared between operators. These are RAN-sharing sites: Crozon (Bouygues–SFR) and the New Deal / DCC 4-operator sites.
   - The files are **UTF-8, not latin-1**.
   - **Band records carry no UL/DL flag** and are licence blocks, not carriers.
2. **Naive radio thresholds would drown the report in false positives.**
   - "~120° spacing" flags 62% of tri-sector sites nationally.
   - "Band not licensed" flags every 4-operator pooled carrier (1,886 band rows in Bouygues Bretagne alone).
   - "Height < 0" flags the Rennes metro.
   - The checks must be aware of whether an emitter is in service, of antenna sharing, and of the site context.
3. **Bouygues' declarations in Bretagne are clean.** With well-designed checks expect dozens of real anomalies, not thousands. Fixtures must contain **decoys** (unusual but genuine configurations) to measure precision. The agent's "large backlog" scenario only exists if you run **nationally, on all four operators** (~2k RAD_003 + ~3k RAD_004 hits).
4. **The real data supports a better check than most of the brief's coverage ones: microwave (FH) link pairing.** 97.8% of Bouygues' 2,682 FH dishes in Bretagne pair with a far-end dish pointing back within ±3°. The 58 that don't are concrete, radio-meaningful anomalies.
5. **With no deadline, the risk is sequencing, not size.**
   - Build the end-to-end product (model → checks → corrections → Excel) *before* propagation.
   - Give dbt, Airflow and Metabase precise roles so they don't duplicate the runner, cron or the Excel report.
     - dbt owns the raw → ref transforms from M1.
     - Airflow and Metabase come with automation (M5).
   - dbt **snapshots** are the wrong tool for release history: they stamp deletions with the time they ran, which breaks backfill. Use a release-keyed incremental model instead.

---

## (a) Critical issues

Ordered by how much damage they would do if left in the brief.

### A1. Wrong key: `AER_ID` is not unique
- **The numbers:** 83,489 `AER_ID` values appear in 2–5 different stations (204,474 rows). In every case the rows sit on the same `SUP_ID`, at the same azimuth and the same height. These are **physical antennas shared between operators**.
- **What it means:**
  - The natural key of an antenna record is `(STA_NM_ANFR, AER_ID)`.
  - `AER_ID` alone identifies the *physical* antenna.
  - Joining `SUP_EMETTEUR` to `SUP_ANTENNE` on `AER_ID` alone produces **1.37 M emitter↔antenna pairs that cross station boundaries**. Every downstream count would be wrong.
- **Bouygues Bretagne:**
  - 4,496 of 8,977 antennas (50%) are shared with SFR, consistent with the Crozon agreement.
  - 551 are shared by all four operators (New Deal / DCC).
  - Only 347 of 1,690 Bouygues stations have no shared antenna at all. Most of the unshared antennas are FH dishes.

### A2. The site/sector/cell premise does not match how ANFR declares a network
- **Multiband panels:** low and mid bands share one panel and one `AER_ID`. Typical combination on one antenna: `GSM 900, UMTS 900, LTE 700, LTE 800, LTE 1800, NR 2100, LTE 2600`.
- **NR 3500 is the only layer on separate antennas.** In Bouygues Bretagne:
  - 1,532 antennas carry NR 3500 only (TAE 79 "faisceaux orientables", i.e. AAS);
  - 303 carry NR 3500 plus all other bands (TAE 80 "tout en 1").
- **Consequences:**
  - cell = émetteur, attached to exactly one antenna;
  - a sector is usually one passive panel plus, optionally, one NR 3500 AAS;
  - RAD_005 ("co-sited antennas for different bands with different azimuths") can only ever compare the AAS with the panel, which is RAD_009.
- **Clustering is not where the difficulty lies:**
  - **Site:** a station is effectively the operator's site. Only 14 same-operator station pairs in Bretagne lie within 100 m, and none share a `SUP_ID`. DBSCAN site clustering earns little within one operator.
  - **Physical site across operators:** this is mostly just `SUP_ID`.

### A3. RAN sharing and frequency pooling break RAD_001 as written
- **4-operator pooled carriers.** Two LTE carriers are declared by **all four operators**, including Free Mobile, which holds no 800 MHz licence. Each operator declares them on ~7k stations nationally:
  - LTE 800: 793.5–813.5 / 834.5–854.5 MHz;
  - LTE 700: 705.5–725.5 / 760.5–780.5 MHz.
- **Effect on a naive RAD_001:** in Bouygues Bretagne these are 1,886 band rows on 162 stations, which a naive "not licensed to this operator" check flags at 100%.
- **What they are:** the New Deal / *dispositif de couverture ciblée* sites, which are RAN-shared *with* frequency pooling.
- **The only other out-of-block rows:** 3 LTE 1800 emitters declaring 1805–1825, 1825–1845 and 1845–1860 MHz, i.e. other operators' 1800 blocks. ARCEP reported a mid-2026 amendment adding **4-operator 1800 MHz pooling on some sites**, so these are probably legitimate too. ⚠ **Verify.**
- **On SFR-shared (Crozon) antennas**, Bouygues declares only its own blocks. That is consistent with sharing *without* frequency pooling. ⚠ **Verify against ARCEP.**
- **Licences also change over time.** ARCEP opened a consultation in July 2026 on reallocating expiring licences (700/800 MHz among others). `licensed_band` must carry `valid_from` / `valid_to`.

### A4. Planned and in-service emitters are mixed
- **How many:** `EMR_DT_SERVICE` is null for **12.1%** of Bouygues' Bretagne emitters (3,978 of 32,913), for example 676 of 4,085 LTE 700 emitters.
- **Meaning:** these are authorised but not (yet) on air. Between the September and October extracts, 231 of them gained a date.
- **What to change:** any configuration check (RAD_004, RAD_009, site_config) must say whether it looks at the *authorised* or the *radiating* network. Otherwise every rollout in progress becomes an anomaly.

### A5. Several thresholds in the brief are naive and would flag correct data
- **RAD_003 "~120° for tri-sector":**
  - Nationally, **62%** of tri-sector sites deviate by more than ±10° from 120/120/120 (65k of 106k).
  - In Bretagne, only 57% of Bouygues' 3-panel sites fall in the 120° bin.
  - Real networks deliberately use 90/90/180 for roads and railways, and 100/120/140 for terrain or traffic.
  - A rule that flags only *gross* geometry finds 3 sites in Bouygues Bretagne and ~2k nationally. The rule: smallest gap < 60° (overlap) or largest gap > 200° (hole).
- **DAT_004 "height < 0":**
  - 10,721 antennas nationally have negative heights.
  - All the Bretagne ones sit on underground supports (`NAT_ID` 8/9, `SUP_NM_HAUT = 0`). Most likely this is the Rennes metro, at −2 m to −33 m.
  - They are correct data.
- **DAT_005 "wrong hemisphere":**
  - All of Bretagne is W.
  - Overseas sites are legitimately S and/or W.
  - The check must be territory-aware, and in practice it reduces to "point inside the declared commune".

### A6. RAD_002 is not feasible as written
`SUP_BANDE` has no direction column, and the two rows of an FDD carrier come in arbitrary order (2,113 vs 2,066 orderings for Bouygues LTE 800). The ranges are **licence blocks**, not channels: 1765–1785 MHz is Bouygues' 2×20 MHz 1800 block. "DL/UL swapped" and "bandwidth not a standard channel width" can't be tested.

What *can* be tested is **duplex structure**:
- the right number of rows for the duplex mode;
- UL/DL inferred by matching each row to the 3GPP band;
- duplex spacing equal to the 3GPP value: B20 −41 MHz (DL below UL), B28 +55, B8 +45, B3 +95, B1 +190, B7 +120;
- frequencies inside the band edges;
- unit sanity (nationally, 2 NR 3500 band rows are declared in **kHz**);
- null frequencies (148 rows in Bouygues Bretagne).

### A7. The propagation section has factual problems
- **Wrong model range:**
  - COST-231 Hata is valid for **1500–2000 MHz**, not "≤ 2 GHz".
  - 700/800/900 MHz need **Okumura–Hata** (150–1500 MHz).
  - 2100 MHz DL (2110–2170) is slightly outside COST-231's range: extrapolation, to be documented.
- **Antenna heights below the models' range:**
  - Both Hata models assume a base-station height of 30–200 m.
  - In Bouygues Bretagne the **median antenna height is 29.4 m** and p5 is 16.7 m, so roughly half the sites sit below the validity range.
- **Reach versus inter-site distance:**
  - A link budget with typical macro defaults gives a low-band *reach* several times larger than the observed inter-site distance (median 2.3 km, p95 5.0 km).
  - Wedge footprints clipped at that reach overlap everywhere. That makes them useless for RAD_007 and for neighbour candidates unless you also model a **dominance** radius.
- **The brief's link budget is DL only.** Coverage is usually **UL-limited** (UE at 23 dBm), especially NR 3500 TDD.
- **Common error:** comparing an RSRP threshold to total EIRP. RSRP is per resource element, so subtract 10·log10(12·N_PRB) first.
- **Unknown inputs:** with no tilt, power or antenna gain, every footprint is driven by the YAML defaults. Fine for plausibility, but it caps how much weight footprint-based checks can carry.

### A8. Expected anomaly volumes are much smaller than the brief imagines
Prototype hit counts:

| Check | Bouygues Bretagne | National, 4 operators |
|---|---|---|
| RAD_003 (gross geometry) | 3 | 1,981 |
| RAD_004 (system missing on ≥ 1 sector) | 8 (13 counting in-service only) | ~3.2k |
| NR 3500 AAS misaligned > 15° from every panel | 4 | 181 |

Consequences:
- **Fixtures are your main source of precision/recall numbers**, and they need decoys.
- **The agent's "thousands of anomalies after integrating another operator" scenario** is credible only on the national 4-operator dataset. For example: develop on Bouygues, then "integrate" SFR or Free.

### A9. Sequencing risk and overlapping tools
*Originally "scope does not fit 9 weeks". You've lifted the deadline, so this is now about order and roles.*

- **Order:** the brief puts propagation (assumption-driven) before the deliverables. Seeing real anomalies in the Excel report first will tell you which coverage checks are worth building and what thresholds they need.
- **Overlapping tools:** without defined roles, the optional tools duplicate existing pieces:
  - dbt tests vs QoD checks;
  - dbt snapshots vs release history;
  - Airflow vs cron;
  - Metabase vs the Excel report.
- See (b) #6 for the split I recommend.

### A10. The agent design contradicts itself
- **Write path:** "all tools are read-only" conflicts with `propose_correction` putting rows into `qod.correction_proposal`.
- **Circular evaluation:**
  - The fixtures, the rules and the injected truth are all written by the same people under the same assumptions.
  - "Proposed corrections match the injected truth" therefore mostly measures the rule generators, not the agent.
- **No trivial baseline:** without one, an LLM verdict of "data error" on everything could look good.

### A11. Release identity is ambiguous
- **Naming:** the file `20261031-export-etalab-data.zip` is titled "novembre 2026". `--release 2026-11` hides which extract you loaded.
- **Re-uploads:** older releases were re-uploaded in July 2026 (2022-03 and 2023-04 extracts), so publication dates are not reliable either.
- **Fix:** use the **extract date** as the release key, and store the publication date plus file checksums.

---

## (b) Suggested modifications, ranked by value

| # | Modification | Why |
|---|---|---|
| 1 | **Re-model on what ANFR actually is** (see Appendix D). | Everything downstream depends on it. The current plan would mis-join antennas and invent sector logic that the data does not need. |
| 2 | **Add three lookups:** `system_map`, `band_3gpp` and a dated `licensed_band` with pooled-carrier rows. | RAD_001, RAD_002 and the cell model all depend on them, and licences change. |
| 3 | **Make every check aware of emitter status, antenna sharing and site context** (indoor/underground, island, FH-only, sunsetting technologies). | Without it, false positives dominate (A3–A5). Precision is what makes a QoD report usable by radio engineers. |
| 4 | **Add exception management and anomaly lifecycle.** | Monthly QoD lives or dies on this. Once an engineer confirms a 90/90/180 corridor site is intentional, it must stop appearing, and the report must say what is *new* this month. |
| 5 | **Fixtures with decoys, plus a frozen real extract.** | Real data has few errors, so precision on *genuine unusual* configurations is the hard part. A small real extract (Licence Ouverte 2.0, with attribution) catches regressions the synthetic network can't. |
| 6 | **Give each optional tool one job.** **dbt** (from M1) owns raw → ref: staging and mart models in SQL, lookups as seeds, generic tests on *transform* invariants, docs and lineage. **QoD checks stay plain `.sql` run by the Python runner.** dbt tests that would fail on *data* problems (e.g. `relationships` on orphans) stay at `warn` or are left out, because those findings belong to DAT_003. **Release history** is a dbt *incremental* model keyed on release order, not a dbt snapshot. **Airflow** (M5) is a thin DAG over the same bash scripts and `dbt build`, in its own compose profile: it adds a new-release sensor, monthly backfill and retries, and `monthly_pipeline.sh` + cron still work alone. **Metabase** (M5) reads `qod`/`ref` through a read-only role, for trends per release/check/operator and a map of anomalous sites. | dbt's DAG, seeds, tests and lineage fit a ~20-model radio model, and the models are still SQL you write. Snapshots stamp deletions with wall-clock time (`hard_deletes` invalidate/new_record), so backfilling 2022–2026 releases would date removals wrongly, and snapshots can't be rebuilt from scratch. Airflow earns its place through backfill and release detection. Metabase earns its place through interactive trends, but its export/import is a paid feature, so dashboards must be provisioned from the repo through the REST API (native SQL questions as versioned `.sql` files). |
| 7 | **Reorder milestones: corrections, Excel and maps before propagation.** | An end-to-end product (load → model → checks → corrections → report) early gives feedback on what engineers need. Propagation is assumption-driven, so it benefits from knowing which anomalies actually show up. |
| 8 | **Fix the propagation spec.** Correct model per band, UL and DL budgets, EIRP per RE, pattern-scaled footprints, *reach* vs *dominance*. | As written, footprints would be several times too large and the model ranges are misstated (A7). |
| 9 | **Reframe the weak checks:** RAD_002 → duplex structure; RAD_005 merged into RAD_009; RAD_006 → height outlier vs local inter-site distance; RAD_007 → evidence feature with low severity; RAD_008 → based on inter-site distance and island-aware; RAD_010 → system/antenna-type/unit/dimension coherence; RAD_011 → change audit with typo-pattern scoring. | Each matches what the data can support (Appendix A). |
| 10 | **Rebuild the correction evidence model** on independent evidence: NR 3500 AAS azimuth on the same sector, the previous release's value, restored spacing, FH pairing. | "Alignment with co-sited bands" is not evidence: co-sited bands share one antenna and one azimuth. The AAS is aligned with its panel in 99.7% of cases, which makes it the best witness of a panel's true azimuth. |
| 11 | **Fix the agent guardrails.** Read-only DB role for the agent; a separate application write path for proposals; hardened `run_sql`; structured output with tool-call citations; an automatic claim verifier (Appendix E). | Removes the contradiction in A10 and makes "every claim traces to a tool result" enforceable rather than aspirational. |
| 12 | **Redesign the agent evaluation** around decoys and trivial baselines, plus a gold SQL set for ask mode (Appendix E). | Makes the scores mean something (A10). |
| 13 | **Release key = extract date; history as SCD2** (`valid_from_release`, `valid_to_release`) built by a dbt incremental model that processes releases in order. Raw kept in the DB only for the last 2–3 releases; source zips archived with checksums so history can be rebuilt by replay. | IDs are stable between releases (`AER_ID`/`EMR_ID`) and monthly churn is < 2%, so SCD2 is compact. Full raw per month nationally costs ~1 GB per release, while a zip is 65 MB. |
| 14 | **Environment from the INSEE 7-level commune density grid**, joined on `COM_CD_INSEE`. Use Filosofi 200 m tiles only for RAD_007. | Zero geoprocessing, and good enough for inter-site distance classes and height thresholds. Watch the COG vintage (commune merges). |
| 15 | **Explicit metropole-only scope, metric work in Lambert-93 (EPSG:2154).** | Overseas territories need other projections and have different licences. Saying so avoids silent errors. |

---

## (c) Suggested additions

### New checks the data supports (ranked)

| Proposed ID | Check | Radio rationale | Evidence on real data |
|---|---|---|---|
| **RAD_012** | **FH link pairing.** Every FH dish should have a far-end dish (same operator, same FH band family) whose bearing matches its azimuth and which points back (azimuth ≈ bearing + 180°). Flag unpaired dishes, and pairs whose length is implausible for the band (E-band 71–86 GHz > ~5 km, 18–23 GHz > ~25 km, because rain fade limits the hop length). | A wrong azimuth or coordinate on a transmission link misleads the backhaul topology and any microwave interference study. It is also an independent witness for site coordinates. | 2,682 dishes; 2,624 (97.8%) pair within ±3° at both ends; 58 unpaired; link length p10 2.5 km / p50 7.3 km / p90 18.7 km; one spurious 114 km match that a length-vs-band rule would reject. |
| **DAT_006** | **Stale authorisations.** An emitter with no `EMR_DT_SERVICE` on a station whose last authorisation (`DTE_MODIF`, else `DTE_IMPLANTATION`) is more than N months old (e.g. 24). | A planning referential that carries "phantom" cells models interference and coverage that does not exist. This is exactly referential QoD. | 3,978 emitters without a date in Bouygues Bretagne; the age distribution is to be computed in M2. |
| **RAD_013** | **Antenna dimension vs lowest band.** Example: an antenna ≤ 1 m carrying 700/800 MHz, or a 2.7 m panel declared as an FH dish. | Antenna gain at low bands needs aperture: a sub-metre low-band macro panel is physically unusual, so the record is probably wrong. | Bretagne dimensions are bimodal: 2.6–2.8 m panels vs 0.3/0.6/0.9 m dishes and ~0.7 m AAS. |
| **RAD_014** | **Pooled-carrier consistency.** A 4-operator pooled carrier declared on a `SUP_ID` where the partner operators do not declare it. | Pooled carriers must be identical for all partners; a mismatch means a missing or extra record in someone's referential. | 162 Bouygues Bretagne stations carry the pooled LTE 800 carrier, and SFR, Free and Orange are present on 160, 156 and 154 of those supports. Worth checking exactly. |
| **DAT_007** | **Antenna above its support.** `AER_NB_ALT_BAS` + dimension > `SUP_NM_HAUT` + tolerance (excluding underground supports). | A wrong height distorts every path-loss computation. | 0 cases > 5 m in Bouygues Bretagne, so it is a regression guard. |
| **DAT_002 (replaced)** | **Duplicate declarations.** Two antennas of one station with identical azimuth, height, type and system set; or two emitters on one antenna with identical system and bands. | Double-counted cells. | `STA_NM_ANFR` is unique, so the original DAT_002 can never fire. Note that FH dishes legitimately carry 2 emitters (dual-band links, e.g. 23 GHz + 80 GHz): 239 cases. |

### Model and data additions
- `physical_antenna` (`AER_ID`), with a `shared_with` operator list; a `sharing_type` on the cell: `own`, `crozon_shared`, `pooled_4op` (the last two to verify).
- Site role: `macro`, `indoor/underground` (`NAT_ID` 8/9/10, TAE 51/59/60), `fh_only` (86 Bouygues stations in Bretagne), `island`. The role drives which checks apply.
- Inter-site distance **per technology layer** (NR 3500 is sparser than LTE 800), computed on radiating cells only.
- Antenna centre height = `AER_NB_ALT_BAS` + dimension/2. The ANFR definition is "hauteur de l'antenne sur son support par rapport au sol"; the column name suggests the *bottom* of the antenna. Document this as an assumption.

### Deliverable additions
- **Cartoradio link per site** in the Excel and maps. `DEM_NM_COMSIS` is the Cartoradio identifier, so engineers can verify in one click.
- **"Évolution du réseau" tab:** technology rollouts and sunsets per release. Between the two extracts I compared, Bouygues removed 590 LTE 2100 emitters in Bretagne (54.6k → 37.1k nationally) and Orange's GSM 900 went from 39.6k to 2.1k emitters. Radio engineers care about this as much as about anomalies.
- **"Exceptions" tab:** waived anomalies with reason, author and expiry.
- **Check quality appendix:** precision and recall of each check on the fixtures.

### Engineering additions
- Idempotent load keyed on the file checksum; `make backfill` for N historical releases (data.gouv keeps releases back to 2022).
- CI (GitHub Actions): `pytest` with a PostGIS service plus `sqlfluff` lint on `sql/`.
- README attribution for Licence Ouverte 2.0 (Etalab) data.
- Optional cross-check source: ARCEP open data (New Deal/DCC site lists, mobile site/technology data on data.arcep.fr).

---

## (d) Revised milestone plan

There's no calendar: you've lifted the deadline, so milestones run in order and the brief's rule still applies (stop at the end of each, summarise what the data revealed, wait for your go-ahead).
- **Effort columns:** "Claude" is scaffolding time including back-and-forth; "You" is *your* hours on what §15 assigns to you, plus review.
- **Primer:** `radio_primer.md` (~10 h) grows one chapter per milestone it supports.

| Milestone | Content | Claude | You |
|---|---|---|---|
| **M0 Discovery + raw** | Docker (PostGIS 16), `fetch_release.sh` / `load_release.sh` (checksum, idempotent, zips archived), `raw` schema, dbt project skeleton with `raw` declared as sources, `data_dictionary.md` (seeded by Appendix C), load the 2026-10-31 + 2026-09-30 extracts | ~1.5 days | ~3 h review + primer ch. 1 (sectorisation, bands) |
| **M1 Radio model (dbt)** | Staging models (decimal comma, DMS, units, dates); seeds `system_map`, `band_3gpp`, `licensed_bands` (**you** compile it from ARCEP, dated), INSEE grid; intermediate models (carrier blocks with UL/DL, circular azimuth clustering into sectors); marts `ref.*`: site / physical_site / antenna / physical_antenna / sector / cell with status and sharing; `site_config`; inter-site distance per layer; dbt generic tests on transform invariants; dbt docs; folium map of one site | ~4 days | 8–10 h (ARCEP table 2–3 h, dbt basics ~2 h, check sectorisation on ~10 sites in Cartoradio) |
| **M2 Checks v1** | Python runner + header validation, `qod` schema with exceptions and fingerprints, fixture generator in ANFR raw format (errors + decoys), `checks_catalog.md` generator. **You write:** DAT_001–007, RAD_001–004, RAD_009, RAD_012 (FH pairing) | ~2.5 days | 20–25 h (~13 checks × 1.5–2 h incl. review) |
| **M3 Corrections + deliverables** | Correction generators (azimuth typo with independent evidence, 360→0, missing band at low confidence), patches ending `ROLLBACK;`, French Excel (Synthèse, per-check, Propositions, Configurations, Distances, Évolution, Exceptions), planning CSV, folium maps | ~3 days | 4–6 h |
| **M4 Propagation, coverage, neighbours** | **You write:** `link_budget.py` (UL + DL), `propagation.py` (Okumura–Hata, COST-231 Hata, 38.901 RMa/UMa) and hand-computed tests. **Claude:** antenna pattern, footprints (reach + dominance) in PostGIS, geometric neighbour candidates + export, coarse best-server map for one département, optional DEM effective height. Checks RAD_006, RAD_007, RAD_008 (inter-site distance + neighbour variant), RAD_010, RAD_013, RAD_014 | ~4 days | 15–19 h (formulas 12–15 h, review of neighbour logic 2–3 h, RAD_007) |
| **M5 History + automation** | Release-keyed SCD2 history (dbt incremental model), backfill of the monthly releases available on data.gouv, `diff`, anomaly lifecycle (new / persisting / resolved), RAD_011 change audit, `monthly_pipeline.sh` + cron; **Airflow** DAG over the same scripts (own compose profile: release sensor, backfill, retries); **Metabase** service with read-only role, dashboard provisioned from the repo via the REST API (native SQL questions as versioned `.sql` files) | ~4.5 days | 5–7 h (+ the dashboard SQL questions if you want to write them) |
| **M6 QoD agent** | Read-only tools, triage + grouping, ask mode, structured output + claim verifier, evaluation (fixtures with decoys, ~25-question gold SQL set, ~50 hand-labelled real anomalies), national 4-operator backlog | ~4 days | 9–11 h (labelling 6–8 h) |
| **Later, optional** | ARCEP cross-check (site lists, DCC), Filosofi 200 m tiles for RAD_007, dbt docs published with GitHub Pages | — | — |

- **Your total:** ≈ 64–81 h of milestone work, plus ~10 h of primer and ~5 h of notebooks ≈ **80–95 h**, at whatever pace suits you.
- **Optional SQL practice beyond §15:** writing the transform models is Claude's job under §15, but `int_sector` (circular azimuth clustering with window functions and wrap-around) and the SCD2 incremental model are good SQL exercises if you want them (question 11).

What changes compared with the brief's §14:
- Corrections and deliverables move ahead of propagation.
- dbt is used from M1, not as a later port, so the transforms are written once.
- Airflow and Metabase come with automation in M5, each with one clear job.
- Neighbours stay in M4, but they are scoped: with no public ground truth, they are judged by internal consistency (intra-site relations, symmetry, distance distribution per environment) and used for the RAD_008 variant.
- RAD_005 disappears (merged into RAD_009).
- Every milestone that touches a check also touches its fixture decoys.

---

## (e) Open questions for you

1. ✅ **Answered — time:** no fixed deadline, exams are not a constraint. The plan in (d) has no calendar.
2. ✅ **Answered — stack:** keep dbt, Airflow and Metabase where they add value. Roles are in (b) #6 and placement in (d).
3. ✅ **Answered — scope:** yes. Bouygues Bretagne for development; checks also run nationally on all four operators for statistics and the agent's backlog.
4. **Shared and pooled sites:** from Bouygues' point of view, should SFR-hosted Crozon antennas and 4-operator pooled sites count as Bouygues cells? Default: yes, because Bouygues declares its own station there, tagged with `sharing_type`.
5. **Licence reference:** which ARCEP reference date do you want for `licensed_bands.csv`? Should the pooled carriers live in that table (as `pooled_4op` rows) or in a separate exceptions list?
6. **Environment:** OK to start with the INSEE 7-level commune grid? Should it be the 2025 version (new methodology) or 2024? Add Filosofi 200 m tiles only for RAD_007?
7. **LLM:** which API model and monthly budget? Do you have hardware for a meaningful Ollama comparison (GPU)? Small local models are weak at tool calling, and measuring that gap is itself an interesting result.
8. **Labelling:** are you willing to hand-label 30–50 real anomalies (~5–6 h), accepting an explicit "unknown" class when public data can't settle it?
9. **Frozen extract:** OK to commit a small ANFR extract (e.g. one commune, or one département for Bouygues only) to the public repo for regression tests, with Licence Ouverte attribution?
10. **Planning export:** any column convention you want to mimic, still vendor-neutral? Default: sites / antennas / cells, with azimuth, height, technology, band, status and sharing.
11. **Transform SQL:** do you want to write some dbt models yourself (e.g. `int_sector`, the SCD2 history model) as extra SQL practice, or keep §15 as is (Claude writes the transforms, you review them)?

### Facts for you to verify (not assumed)
- **Bouygues blocks as observed in the data**, to be checked against ARCEP decisions (MHz, UL / DL):

  | Band | Observed block |
  |---|---|
  | 700 | 718–723 / 773–778 (ARCEP: 1 × 5 MHz duplex in 2015, consistent) |
  | 800 | 791–801 / 832–842 |
  | 900 (GSM/UMTS) | 880.1–889.9 / 925.1–934.9, also 880.1–888.8 / 925.1–933.8 on ~25% of emitters |
  | 1800 | 1765–1785 / 1860–1880 |
  | 2100 (LTE/NR/UMTS) | 1935.3–1950.1 / 2125.3–2140.1, plus UMTS TDD 1900.1–1905.1 |
  | 2600 | 2535–2550 / 2655–2670 |
  | 3500 (TDD) | 3570–3640 |

- **Pooled carriers** (LTE 800 793.5–813.5 / 834.5–854.5; LTE 700 705.5–725.5 / 760.5–780.5) and the **4-operator 1800 pooling** (3 Bouygues Bretagne emitters).
- **Validity ranges** of Okumura–Hata, COST-231 Hata and 3GPP TR 38.901 RMa/UMa (TR 38.901 §7.4.1, Table 7.4.1-1). In particular, RMa's frequency range and its validation limit.
- **Whether Crozon involves frequency pooling** for any band. The data suggests no on 2G/3G/4G.

---

## Appendix A — Feasibility matrix

Verdicts: ✅ feasible as written · 🟡 feasible with changes · ❌ not feasible as written.

### A.1 Domain entities (§5)

| Entity | Verdict | Columns | Notes |
|---|---|---|---|
| `site` | 🟡 | `SUP_STATION.STA_NM_ANFR`, `ADM_ID`; `SUP_SUPPORT.*` | Operator site = station (1,690 stations ↔ 1,691 supports in Bouygues Bretagne). Physical site across operators ≈ `SUP_ID`. DBSCAN (eps ≥ 50 m, given ±30 m coordinate precision) only to merge distinct `SUP_ID`s at one location: optional. |
| `sector` | 🟡 | `SUP_ANTENNE.AER_NB_AZIMUT`, `AER_FG_RAYON`, `TAE_ID`; systems from `SUP_EMETTEUR` | Circular clustering of *directional mobile* antennas per station (tolerance 15–20°). Exclude FH (TAE 17 / system FH), omni (`N`), indoor. Result in Bretagne: 1,438 three-sector, 131 two-sector, 18 four-sector, 9 one-sector, 1 five-sector site. |
| `cell` | ✅ (simpler than the brief) | `SUP_EMETTEUR.EMR_ID`, `EMR_LB_SYSTEME`, `EMR_DT_SERVICE`; `SUP_BANDE.*` | Cell = emitter, joined to the antenna on **(`STA_NM_ANFR`, `AER_ID`)**. Not a 3GPP cell: no cell ID, no carrier count. Add a status column from `EMR_DT_SERVICE`. |
| `antenna` | 🟡 | `SUP_ANTENNE.*` | Key (`STA_NM_ANFR`, `AER_ID`); physical antenna = `AER_ID` (shared across operators). |
| `licensed_band` | 🟡 | external (ARCEP) | Must be dated and include pooled carriers. Built by hand from ARCEP: you own it. |
| `site_environment` | 🟡 | `SUP_SUPPORT.COM_CD_INSEE` (+ INSEE grid) | The commune grid is a CSV join; Filosofi 200 m is optional. `COM_CD_INSEE` is never null nationally. |
| `site_config` | ✅ | derived | Very regular: one panel per sector carries all bands, so inconsistencies are rare and meaningful. |
| `inter_site_distance` | ✅ | derived | KNN with `<->` on EPSG:2154. Bouygues Bretagne mobile→mobile: p5 0.33 / p25 1.3 / p50 2.3 / p75 3.4 / p95 5.0 / max 23.7 km. Compute per layer and exclude FH-only sites. |
| `cell_neighbour` | 🟡 | derived | Geometry is feasible, but there is no public ground truth to validate against. Judge it by internal consistency (intra-site, symmetry, distance per environment); built in M4. |

### A.2 Checks (§6)

Hit counts are scratch prototypes, indicative only.

| Check | Verdict | Columns | Evidence | Change |
|---|---|---|---|---|
| DAT_001 | 🟡 | `AER_NB_AZIMUT`, `AER_FG_RAYON`, `AER_NB_ALT_BAS`, `COR_*`, `BAN_NB_F_*` | Coordinates never null; azimuth null only on omni or blank-flag antennas (33 in Bouygues Bretagne, `AER_FG_RAYON` ∈ {`D`,`N`,`' '`}); 1 directional antenna without azimuth nationally across all 4 operators; 148 band rows with null frequency | Condition on `AER_FG_RAYON = 'D'`; add null frequencies |
| DAT_002 | ❌ | `STA_NM_ANFR` | 198,174 rows = 198,174 distinct ids | Replace with duplicate declarations (see (c)) |
| DAT_003 | ✅ | all keys | Nationally: 37 antennas without station, 836 emitters without antenna (30 in Bouygues Bretagne), 17 bands without emitter, 1 station without support, 37 antenna `SUP_ID` not among its station's supports | Join on (`STA_NM_ANFR`, `AER_ID`) |
| DAT_004 | 🟡 | `AER_NB_AZIMUT`, `AER_NB_ALT_BAS`, `NAT_ID`, `SUP_NM_HAUT`, `COR_NB_SC_*` | Azimuth = 360: 68 nationally; no negative azimuths; negative heights 10,721 nationally (underground); 1 DMS with seconds = 60 | Aware of support nature; add DMS validity and antenna-vs-support height |
| DAT_005 | 🟡 | `COR_*`, `COM_CD_INSEE` | Coordinates clean: the 12 metropolitan points outside a France bounding box are offshore off Dunkirk; W and S legitimate | IGN polygons with matching COG vintage, 50 m buffer, territory-aware; lat/lon swap tested on fixtures only |
| RAD_001 | 🟡 | `EMR_LB_SYSTEME`, `BAN_NB_F_DEB/FIN`, `BAN_FG_UNITE`, `ADM_ID` | Naive version: 1,886 false positives (pooled carriers) + 3 LTE 1800 rows probably pooled | Dated licence table + pooled rows; system/band consistency via `band_3gpp` |
| RAD_002 | ❌ | `SUP_BANDE.*` | No UL/DL flag; licence blocks, not channels; unordered rows | Reframe as duplex structure (A6) |
| RAD_003 | 🟡 | sector azimuths | The 120° ± 10 rule flags 62% of tri-sector sites nationally; the gross-geometry rule flags 3 / 1,981 | Gross anomalies only; severity by environment and site role |
| RAD_004 | 🟡 | emitters per sector, `EMR_DT_SERVICE` | 8 Bouygues Bretagne sites (13 counting in-service only); ~3.2k nationally | Status-aware; configurable list of technologies being retired (LTE 2100, GSM, UMTS) |
| RAD_005 | ❌ | — | Multiband panels share one `AER_ID`; only the NR 3500 AAS is separate | Merge into RAD_009 |
| RAD_006 | 🟡 (weak) | `AER_NB_ALT_BAS`, `AER_NB_DIMENSION`, inter-site distance, environment | Heights p5 16.7 / p50 29.4 / p95 46.1 / max 74.2 m (all mobile antennas); no tilt, no ground altitude | Statistical outlier vs local inter-site distance per environment, low severity; optional DEM |
| RAD_007 | 🟡 (weak) | footprint + population grid | Needs footprints + Filosofi; on the Breton coast, sectors facing the sea are common and often deliberate (coastline, beaches, ferries) | Evidence feature for corrections, low severity |
| RAD_008 | ✅ | inter-site distance | Maximum 23.7 km nearest-neighbour distance = islands | Based on inter-site distance and island-aware; neighbour-based variant once neighbours exist (M4) |
| RAD_009 | ✅ | AAS vs panel azimuths, systems per site | 1,531 / 1,536 AAS (on stations that also have a passive panel) within 5° of a panel; 4 Bouygues Bretagne / 181 national misaligned by > 15° | Absorb RAD_005; add "NR 3500 without an LTE anchor" (NSA assumption, to verify per operator) |
| RAD_010 | 🟡 (trivial as written) | `EMR_LB_SYSTEME`, `TAE_ID`, `BAN_FG_UNITE`, `AER_NB_DIMENSION` | FH is explicitly labelled (`FH`, TAE 17, GHz); no antenna mixes FH and mobile; 2 FH emitters on non-dish antennas nationally | FH exclusion is a model filter; the check becomes coherence of system × type × unit × dimension |
| RAD_011 | 🟡 | history | IDs stable; between the two extracts, 3 azimuth changes (315→310, 173→176, 314→319) and 24 height changes on 8.9k antennas | Change audit + typo-pattern score; needs ≥ 3 releases of history |

### A.3 Propagation and coverage (§7–8)

| Module | Verdict | Notes |
|---|---|---|
| `link_budget.py` | 🟡 | No power in ANFR, so YAML defaults per band. Compute **UL and DL** maximum allowable path loss and take the minimum. Compare RSRP to **EIRP per RE**. Include body loss, penetration loss per environment, shadowing margin. |
| `propagation.py` | 🟡 | Okumura–Hata 700–900 MHz; COST-231 Hata 1800–2100 MHz (2100 slightly out of range); 38.901 RMa/UMa for 2600 and 3500 MHz (optionally all bands as a cross-check in a notebook). Document heights below 30 m as extrapolation. |
| `antenna_pattern.py` | ✅ | Horizontal pattern as written; no vertical pattern or tilt (unknown). |
| `footprint.py` | 🟡 | Two radii: **reach** (link budget) and **dominance** (≈ ⅔ × local inter-site distance for a tri-sector layout, where sector reach on a hexagonal grid is 2R = ⅔·ISD). Shape: pattern-scaled radius r(φ) = r₀·10^(A(φ)/(10·n)), with n the path-loss exponent (~3.5) — a "petal" instead of a hard wedge. |
| Best-server map | 🟡 | Feasible; low precision without power or tilt, so treat it as a visual sanity check for one département (M4). |
| `neighbours.py` | 🟡 | Geometry is feasible, but there is no public ground truth, so evaluate by internal consistency. RAD_008's main variant does not need it (M4). |

---

## Appendix B — Radio parameters: what ANFR gives and what it doesn't

**Provided**

| Parameter | Columns | Caveats |
|---|---|---|
| Support position | `COR_NB_DG/MN/SC_LAT`, `COR_CD_NS_LAT`, `…_LON`, `COR_CD_EW_LON` | WGS84 DMS, **integer seconds**: ±31 m N–S, ±21 m E–W at 48°N |
| Support nature, height, owner | `NAT_ID`, `SUP_NM_HAUT`, `TPO_ID` | Owner reveals towercos (Hivory, Cellnex, Phoenix, TDF, ATC, Totem) |
| Commune | `COM_CD_INSEE`, `ADR_NM_CP` | Commune code vintage to check against the COG |
| Operator | `SUP_STATION.ADM_ID` | Bouygues Telecom = 6, Orange = 23, SFR = 137, Free Mobile = 240 |
| Antenna type (coarse) | `TAE_ID` | Panneau, parabolique, faisceaux orientables (AAS), tout-en-1, indoor… not a model |
| Antenna dimension | `AER_NB_DIMENSION` (m) | Largest dimension |
| Directional flag | `AER_FG_RAYON` | `D` / `N` / blank |
| **Azimuth** | `AER_NB_AZIMUT` | Integer degrees; directional antennas only |
| Antenna height above ground | `AER_NB_ALT_BAS` | Probably the bottom of the antenna; negative underground |
| Technology + band | `EMR_LB_SYSTEME` | Free label: 12 values for Bouygues, 18 for the 4 operators nationally (incl. `5G NR 700`, `LTE 900`, `… Expe`) |
| In-service date | `EMR_DT_SERVICE` | Null = authorised, not on air |
| Frequency blocks | `BAN_NB_F_DEB`, `BAN_NB_F_FIN`, `BAN_FG_UNITE` | Licence or pooled blocks, unit K/M/G, no direction |
| Authorisation dates | `DTE_IMPLANTATION`, `DTE_MODIF`, `DTE_EN_SERVICE` | Station level |
| Cartoradio id | `DEM_NM_COMSIS` | For deep links |

**Not provided:** mechanical/electrical tilt, transmit power / EIRP, antenna gain / beamwidth / model / manufacturer, PCI / PSC / BSIC, cell ID (ECGI/NCI), TAC, EARFCN / NR-ARFCN and carrier bandwidth (only blocks), number of carriers, MIMO / AAS configuration, TDD pattern, ground altitude of the site, real neighbour relations, traffic and KPIs, UL/DL direction of band rows, which operator hosts a shared RAN (only partly inferable).

**What follows from that:**
1. **Azimuth, height, position and technology/band are the radio core.** The best checks are geometric and structural (sectors, layers, FH pairing, history), not coverage-based.
2. **Footprints are plausibility envelopes driven by assumptions.** Any check built on them gets low severity and acts as evidence, not proof.
3. **No overshooting verdict without tilt.** RAD_006 can only say "unusually high for its neighbourhood".
4. **No PCI, neighbour or frequency-plan checks** like those a planning team runs on its own referential. Say so in the primer and the README rather than faking them.
5. **Heights are above ground, not above sea level.** Effective height needs a DEM (IGN BD ALTI / RGE ALTI, public). Optional.

---

## Appendix C — Data facts (seed for `docs/data_dictionary.md`)

### C.1 Files

**Release:** `20261031-export-etalab-data.zip` (65 MB → 376 MB) and `20261031-export-etalab-ref.zip`. **Format:** UTF-8, `;`, CRLF, header row, decimal comma (`150,4`), dates `dd/mm/yyyy`, empty = null. **Official description:** ANFR "Description des tables" (2019-08).

| File | Rows (national) | Columns | Key |
|---|---|---|---|
| `SUP_SUPPORT.txt` | 199,290 | `SUP_ID; STA_NM_ANFR; NAT_ID; COR_NB_DG_LAT; COR_NB_MN_LAT; COR_NB_SC_LAT; COR_CD_NS_LAT; COR_NB_DG_LON; COR_NB_MN_LON; COR_NB_SC_LON; COR_CD_EW_LON; SUP_NM_HAUT; TPO_ID; ADR_LB_LIEU; ADR_LB_ADD1; ADR_LB_ADD2; ADR_LB_ADD3; ADR_NM_CP; COM_CD_INSEE` | (`SUP_ID`, `STA_NM_ANFR`): one row per support × station |
| `SUP_STATION.txt` | 198,174 | `STA_NM_ANFR; ADM_ID; DEM_NM_COMSIS; DTE_IMPLANTATION; DTE_MODIF; DTE_EN_SERVICE; STA_NM_USER` | `STA_NM_ANFR` (unique) |
| `SUP_ANTENNE.txt` | 674,802 | `STA_NM_ANFR; AER_ID; TAE_ID; AER_NB_DIMENSION; AER_FG_RAYON; AER_NB_AZIMUT; AER_NB_ALT_BAS; SUP_ID` | (`STA_NM_ANFR`, `AER_ID`); `AER_ID` alone is **not** unique |
| `SUP_EMETTEUR.txt` | 2,464,000 | `EMR_ID; EMR_LB_SYSTEME; STA_NM_ANFR; AER_ID; EMR_DT_SERVICE` | `EMR_ID` (unique) |
| `SUP_BANDE.txt` | 4,734,030 | `STA_NM_ANFR; BAN_ID; EMR_ID; BAN_NB_F_DEB; BAN_NB_F_FIN; BAN_FG_UNITE` | `BAN_ID` (unique) |
| `SUP_NATURE.txt` | 38 | `NAT_ID; NAT_LB_NOM` | |
| `SUP_EXPLOITANT.txt` | 189 | `ADM_ID; ADM_LB_NOM` | |
| `SUP_PROPRIETAIRE.txt` | 84 | `TPO_ID; TPO_LB` | |
| `SUP_TYPE_ANTENNE.txt` | 83 | `TAE_ID; TAE_LB` | |

**Not in the release:** a systems lookup. The brief expected one.

**Supports:**
- 55,825 supports host 1 station, 19,126 host 2, 9,001 host 3, 9,824 host 4.
- 732 stations span more than one support.

### C.2 Scope: Bouygues Telecom (`ADM_ID = 6`), Bretagne (`COM_CD_INSEE` 22/29/35/56)

**Operator ranking (stations nationally):**

| Operator | Stations |
|---|---|
| Bouygues | 35,379 |
| Orange | 34,815 |
| Free Mobile | 33,830 |
| SFR | 33,183 |

**Bouygues in Bretagne:**
- **Stations:** 1,690 (22: 342 · 29: 438 · 35: 534 · 56: 376), on 1,691 supports.
  - 1,604 carry mobile systems; 86 are FH-only.
- **Antennas:** 8,977.
  - 4,758 mobile antennas carrying non-NR3500 systems (4,298 TAE 16 "Panneau", 303 TAE 80 "Tout en 1"…);
  - 1,532 NR 3500-only AAS (TAE 79);
  - 2,682 FH dishes (TAE 17);
  - 5 with no emitter.
- **Emitters (32,913) by system:**

  | System | Emitters |
  |---|---|
  | LTE 800 | 4,661 |
  | LTE 1800 | 4,206 |
  | UMTS 900 | 4,171 |
  | LTE 700 | 4,085 |
  | NR 2100 | 4,000 |
  | LTE 2600 | 2,972 |
  | GSM 900 | 2,968 |
  | FH | 2,921 |
  | NR 3500 | 1,835 |
  | LTE 2100 | 1,063 |
  | UMTS 2100 | 25 |
  | GSM 1800 | 6 |

- **Band rows:** 61,431.
  - Units: M 58,230, G 3,043 (FH), null 158.
  - Bands per emitter: 1 → 4,625 (TDD, FH); 2 → 28,160 (FDD); 3 → 27 (UMTS 2100 FDD + TDD); 4 → 101.
- **Technology notes:**
  - LTE 2100 and NR 2100 declare the **same block**, consistent with DSS.
  - GSM 900 and UMTS 900 share the same 900 block.
  - FH dishes may carry 2 emitters in different bands (dual-band links, 239 cases).
- **Sharing:**
  - 4,496 antennas shared with SFR;
  - 551 with SFR + Orange + Free;
  - 14 with other partner combinations;
  - 3,916 not shared (mostly FH and some mobile).
  - Per station: 1,174 partly shared, 169 fully shared, 347 not shared.
- **Pooled carriers on Bouygues Bretagne stations:**
  - LTE 800 793.5–813.5 on 162 stations;
  - LTE 700 705.5–725.5 on 155 stations;
  - both on 152 stations.

### C.3 Change between two extracts (2026-09-30 → 2026-10-31)

**National:**

| Operator × system | Emitters before → after |
|---|---|
| Orange GSM 900 | 39,616 → 2,125 |
| Bouygues LTE 2100 | 54,624 → 37,114 |

Most other layers grew by 0.5–2%.

**Bouygues Bretagne:**
- **Stations:** 1,677 → 1,690.
- **Antennas:** 80 new, 19 removed, 8,897 kept.
- **Changes on kept antennas:** 3 azimuth changes, 24 height changes.
- **Emitters:**
  - 590 LTE 2100 removed (and 20 FH);
  - 316 added (LTE 700 77, NR 2100 54, LTE 1800 51, LTE 2600 46, LTE 800 44, FH 36, NR 3500 6, UMTS 900 2);
  - 6 moved to another antenna;
  - 231 gained an in-service date.

### C.4 Coordinate and date sanity
- `COM_CD_INSEE` is never null.
- Hemispheres nationally: N/E 159,942 · N/W 34,661 · S/E 3,465 · S/W 1,222.
- Station dates: `DTE_EN_SERVICE` < `DTE_IMPLANTATION` for 2,671 Bouygues stations nationally. This is probably re-authorisation, not an error, so it is not proposed as a check.
- `STA_NM_USER` is the declarant code (Bouygues 275, SFR 270, Orange 229, Free 099). It is also embedded in `STA_NM_ANFR` (département + declarant + sequence); see `docs/data_dictionary.md` §3. *(Corrected in M0: an earlier version called it useless.)*

---

## Appendix D — How the radio model should be built

1. **Staging** (typed, still one row per ANFR record):
   - parse the decimal comma;
   - DMS → decimal degrees with sign from the hemisphere;
   - geometry in EPSG:4326 plus EPSG:2154 for metropolitan France;
   - frequencies → MHz using `BAN_FG_UNITE`;
   - dates → `date`;
   - `EMR_LB_SYSTEME` → `system_map` (technology, nominal band, duplex mode, `is_mobile`).
2. **Band rows → carrier blocks:**
   - match each row to `band_3gpp` to infer UL or DL;
   - for FDD, pair the UL and DL rows and keep the duplex spacing;
   - for TDD, keep one row;
   - anything that doesn't match becomes RAD_002 material.
3. **Antenna:**
   - key (`STA_NM_ANFR`, `AER_ID`);
   - `physical_antenna` = `AER_ID`, with its list of operators;
   - flags: `is_fh` (system FH or TAE 17), `is_indoor` (TAE 51/59/60 or `NAT_ID` 8/9/10), `is_directional`.
4. **Sector** (per station, mobile directional antennas only):
   - sort azimuths on the circle and split at gaps larger than the tolerance (15–20°) — circular single-linkage. Handle the 350°/10° wrap-around by rotating to start at the largest gap.
   - A sector usually holds 1 panel, plus 1 AAS when NR 3500 is deployed.
   - **Stable sector id** = station + smallest `AER_ID` in the cluster, so diffs between releases don't churn ids. Never number sectors by azimuth order, because one azimuth fix would renumber everything.
5. **Cell:**
   - emitter → (station, antenna) → sector;
   - status: `radiating` (in-service date present) or `authorised`;
   - `sharing_type`: `own`, `shared_antenna`, `pooled_4op`.
6. **Site:**
   - station (operator view) + `physical_site` (`SUP_ID`, optionally merged by DBSCAN at ≥ 50 m);
   - role: `macro`, `indoor`, `fh_only`, `island`.
7. **Derived:**
   - `site_config` over *radiating* cells;
   - inter-site distance per technology layer (KNN, EPSG:2154, macro radiating sites only);
   - environment from the commune grid.

---

## Appendix E — Agent: design fixes and a credible evaluation

### Guardrails
- **Two DB roles:**
  - `qod_agent_ro`: `SELECT` on a whitelist of `ref` / `qod` *views* only (not `raw`), `default_transaction_read_only = on`, `statement_timeout = 5s`, a small `work_mem`.
  - The application's own role writes proposals.
- **`propose_correction` becomes an application function, not a DB write by the agent.** It runs the rule-based generator. The agent can only *select* a candidate that the generator returned (by id) and attach a rationale. It never supplies values.
- **`run_sql` hardening:**
  - parse with `sqlglot`: exactly one `SELECT`, no `INTO`, no functions on a denylist (`pg_sleep`, `pg_read_file`, `dblink`, `set_config`, `lo_*`…);
  - wrap as `SELECT * FROM (<q>) t LIMIT n`;
  - truncate results before they go to the LLM.
- **Structured output** (JSON schema):
  - `verdict` ∈ {`data_error`, `genuine_choice`, `field_check`}, `confidence`;
  - `evidence[]` = {claim_fr, tool_call_id, field};
  - `proposal_id | null`, `ticket_fr`.
- **Claim verifier:**
  - every number and identifier in `claim_fr` must appear in the cited tool output; otherwise the answer is rejected and regenerated once, then downgraded to `field_check`;
  - this makes the "every claim traces to a tool result" rule mechanical.
- **Reproducibility:**
  - temperature 0;
  - model id + prompt hash + tool outputs stored per anomaly;
  - a token budget per anomaly.
- **Untrusted text:** ANFR free-text fields (addresses) are passed as quoted data, never as instructions.

### Evaluation
- **Fixtures with errors and decoys.** About 20 injected errors plus about 10 *genuine but unusual* configurations, for example:
  - a 90/90/180 corridor site;
  - an underground metro;
  - a pooled carrier;
  - DSS LTE/NR on the same block;
  - a dual-band FH dish;
  - an island site;
  - authorised-not-radiating emitters;
  - a sector deliberately facing the sea.
- **Metrics:**
  - verdict accuracy;
  - **false "data error" rate on decoys** (the metric radio engineers will care about);
  - grouping quality as pairwise F1 or ARI against the injected root cause;
  - faithfulness (% of claims that pass the verifier);
  - correction agreement, scored only where the rules produced a candidate.
- **Baselines** (the agent must beat both):
  - **(1) rules only:** `data_error` if a correction candidate exists with confidence ≥ τ, otherwise `field_check`; grouping = same site;
  - **(2) LLM without tools:** same prompt, anomaly row only. This shows the tools matter.
- **Ask mode:** ~25 French questions with gold SQL, scored by **execution accuracy** (result sets equal), not string match.
- **Real labelled set:** 30–50 anomalies, with "unknown" allowed. Report agreement on the known ones with Wilson 95% intervals; at n = 50, expect ±~14 points, and say so.
- **Backlog:** national, four operators (thousands of hits), so batch mode and grouping are exercised for real.

---

## Sources and reproduction

**Data and official documentation:**
- ANFR dataset: <https://www.data.gouv.fr/datasets/551d4ff3c751df55da0cd89f>
- ANFR "Description des tables": <https://static.data.gouv.fr/resources/donnees-sur-les-installations-radioelectriques-de-plus-de-5-watts-1/20190904-044845/2019-08-description-des-tables.pdf>

**ARCEP, licences and sharing:**
- Spectrum holdings page: <https://www.arcep.fr/la-regulation/grands-dossiers-reseaux-mobiles/la-couverture-mobile-en-metropole/le-patrimoine-de-frequences-des-operateurs-mobiles.html>
- Allocation table (Nov 2020): <https://www.arcep.fr/fileadmin/reprise/dossiers/frequences/attributions-frequences-operateurs-mobiles-metropole-novembre2020.pdf>
- 700 MHz award: <https://www.arcep.fr/la-regulation/grands-dossiers-reseaux-mobiles/les-frequences-en-france/attribution-frequences-bande-700mhz.html>
- Reallocation consultation (July 2026): <https://www.arcep.fr/uploads/tx_gspublication/consultation-modalites-reattributions-frequences-mobiles-hexagone-juillet2026.pdf>
- Infrastructure sharing: <https://www.arcep.fr/la-regulation/grands-dossiers-reseaux-mobiles/le-partage-dinfrastructures-mobiles.html>
- Network sharing news (Oct 2025): <https://www.arcep.fr/actualites/actualites-et-communiques/detail/n/partage-de-reseaux-mobiles-301025.html>
- Network sharing news (July 2026): <https://www.arcep.fr/actualites/actualites-et-communiques/detail/n/mutualisation-des-reseaux-mobiles-090726.html>
- New Deal mobile: <https://www.arcep.fr/la-regulation/grands-dossiers-reseaux-mobiles/la-couverture-mobile-en-metropole/le-new-deal-mobile.html>

**INSEE density grid:**
- 2025 grid: <https://www.insee.fr/fr/information/8571524>
- Earlier versions: <https://insee.fr/fr/information/6439600>

**Tooling (dbt, Metabase):**
- dbt snapshot `hard_deletes` (deleted rows get the run time): <https://docs.getdbt.com/reference/resource-configs/hard-deletes>
- dbt snapshot strategies: <https://docs.getdbt.com/reference/resource-configs/strategy>
- Metabase serialization (Pro/Enterprise only): <https://www.metabase.com/docs/latest/installation-and-operation/serialization>

**Propagation references to look up:**
- Hata (1980), "Empirical formula for propagation loss in land mobile radio services", IEEE Trans. Veh. Tech.;
- COST Action 231 final report, ch. 4;
- 3GPP TR 38.901 §7.3 (antenna pattern), §7.4.1 (path loss, Table 7.4.1-1);
- 3GPP TS 36.101 / 38.101-1 (band edges and duplex).

**Reproduction:** the numbers above come from throwaway scripts run on a scratch SQLite copy of the two extracts. The same queries will be rewritten as SQL in `notebooks/` during M0–M1 so they live in the repo.
