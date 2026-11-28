# RadioRef QoD — Project brief for Claude Code

## 1. Context

I'm an engineering student at INPT (telecom/networks background: LTE, 5G NR, radio propagation; plus ML/MLOps and data engineering). In February 2027 I start a 6-month internship in a **radio network design (conception radio) team** at a mobile operator's engineering subsidiary. My internship topic is:

> *Qualité des données des référentiels de conception radio : détection, correction et automatisation des contrôles.*

In practice the role is **radio engineering expressed through SQL, Python and scripting**. The reference databases describe the radio network: sites, supports, antennas, azimuths, heights, frequency bands, technologies, equipment. A data error there is a radio problem. A wrong azimuth breaks coverage predictions, neighbour plans and interference studies in the planning tool.

This project is a **public-data rehearsal** of that internship: a toolkit that understands the radio network in an ANFR-style reference database, detects what is wrong with it **from a radio engineering point of view**, and proposes corrections.

**Balance:** this is a radio project first. The data stack (SQL, Python, bash) is the means, not the goal. Every check must have a **radio justification** (what goes wrong in the network or in planning studies if this error stays).

**Hard constraint:** use only public data (ANFR, ARCEP, INSEE, IGN). No company data, names or internal tools. The repo will be public on GitHub.

## 2. Data sources

**Main: ANFR, *Données sur les installations radioélectriques de plus de 5 watts*.** Data.gouv.fr dataset id `551d4ff3c751df55da0cd89f`, API `https://www.data.gouv.fr/api/1/datasets/551d4ff3c751df55da0cd89f/`. Monthly: a data zip (~65 MB, 376 MB unzipped) plus a reference zip. Verified on the 2026-10-31 extract (details in `docs/brief_review.md`, Appendix C):

- `SUP_SUPPORT`: one row per support × station; DMS coordinates with **integer seconds** (±30 m) plus hemisphere, support height, nature, owner, `COM_CD_INSEE`
- `SUP_STATION`: one per operator per support (`STA_NM_ANFR` unique), operator `ADM_ID`, authorisation and in-service dates, Cartoradio id `DEM_NM_COMSIS`
- `SUP_ANTENNE`: type, dimension, directional flag, **azimuth**, height above ground. Key is (`STA_NM_ANFR`, `AER_ID`): **`AER_ID` alone is shared by operators** on RAN-shared antennas. One antenna is usually a **multiband panel** carrying up to 8 systems
- `SUP_EMETTEUR`: one emitter per system per antenna; `EMR_LB_SYSTEME` is a **free label** (no systems lookup table); `EMR_DT_SERVICE` null = authorised, not on air
- `SUP_BANDE`: frequency blocks per emitter, unit K/M/G, **no UL/DL flag** (an FDD carrier is two rows in any order); the blocks are licence or pooled blocks, not carriers
- lookup tables: support nature, owners, operators, antenna types
- Format: **UTF-8** (not latin-1), `;`, CRLF, decimal comma, dates `dd/mm/yyyy`
- Release key = **extract date** in the file name (e.g. `2026-10-31`, published as "novembre 2026")

**Supporting sources (public):**
- ARCEP: frequency allocations per operator and band, used to build the `licensed_band` lookup, **dated** (licences are being reallocated). It must include the 4-operator pooled carriers (New Deal / DCC sites) and any pooling agreements. Verify the bands against ARCEP, don't hard-code from memory.
- INSEE 7-level commune density grid (`grille communale de densité`), joined on `COM_CD_INSEE`, to classify each site's environment. Filosofi 200 m tiles are only needed for RAD_007.
- IGN Admin Express or geo.api.gouv.fr: commune polygons (same COG vintage as the ANFR commune codes).
- Optional: ANFR's *Données sur les réseaux mobiles* or ARCEP open data (site lists, DCC) as a cross-check.

Before building on it, write `docs/data_dictionary.md` from the verified facts above, plus the list of radio parameters ANFR **does not** provide: tilt, power/EIRP, gain/beamwidth/model, PCI, cell id, carrier bandwidth, MIMO/TDD config, ground altitude, neighbours. We don't pretend otherwise.

Development scope: **one operator (Bouygues Telecom), one region (Bretagne)**, metropolitan France only. The pipeline must scale to the whole country. Statistics and the agent backlog run **nationally on all four operators** (single-region data for one operator is too clean to produce a real backlog).

## 3. Goals

1. **Rebuild the radio network view** from raw ANFR records: site → sector → cell (technology + band), with antenna orientation, height, environment, **status** (radiating / authorised) and **sharing** (own / shared antenna / pooled carrier).
2. **Radio-aware quality checks** (sectorisation, band/technology consistency, microwave link geometry, antenna height vs inter-site distance, coverage plausibility), alongside the basic data checks (completeness, integrity, duplicates). Checks know about status, sharing and site context, and their precision is measured on fixtures that include genuine-but-unusual decoys.
3. **Propagation and coverage module:** link budget plus an empirical path-loss model to estimate each sector's plausible reach and dominance area and use it in the checks.
4. **Geometric neighbour generation:** build automatic neighbour candidates per cell (the way a planning tool does), and use them to flag radio inconsistencies.
5. **Explainable correction proposals** as reviewable SQL, never applied automatically.
6. **French Excel report** for radio engineers, plus a **planning-tool-style export** (sites / transmitters / cells CSV).
7. **Monthly automation and history** (bash + cron, history between releases, anomaly lifecycle, exceptions for validated genuine configurations).
8. **QoD AI agent** that helps an engineer absorb a large anomaly backlog (e.g. after integrating another operator's network, demonstrated on the national four-operator data): it triages, investigates, explains in radio terms and drafts corrections, with a human validating everything.

## 4. Tech stack (fixed)

- PostgreSQL 16 + PostGIS (Docker Compose)
- Python 3.11+: `psycopg` (v3), `pandas`, `numpy`, `geopandas`/`shapely`, `openpyxl`, `typer`, `pydantic-settings`, `logging`, `pytest`, `folium` (sector maps for inspection)
- Bash (`curl`, `unzip`, `psql \copy`), cron
- `Makefile` as the single entry point
- **dbt** (dbt-postgres) owns the raw → ref transforms from M1: staging / intermediate / mart models in SQL, lookups as seeds, generic tests on transform invariants, docs and lineage. Release history is a dbt incremental model keyed on release order (not a dbt snapshot: snapshots stamp deletions with run time, which breaks backfill). The QoD checks stay as plain `.sql` files run by the Python runner. The runner owns the check headers, `radio_impact_fr` and the `qod.*` history, and writing the checks as raw SQL is the SQL practice I want. dbt tests that would fail on *data* problems (e.g. orphans) stay at `warn`: those findings belong to the QoD checks.
- `sqlglot` (agent `run_sql` validation only); GitHub Actions CI (`pytest` with a PostGIS service, `sqlfluff`)
- **Notebooks** in `notebooks/` for exploration and radio analysis (inter-site distance distributions, site configuration stats, propagation sanity checks). Reusable logic still goes into `src/`.
- **Orchestrator** (Airflow, own compose profile) for the monthly pipeline, *on top of* the bash scripts and `dbt build`, not replacing them: new-release sensor on the data.gouv API, monthly backfill, retries. `monthly_pipeline.sh` + cron must still work on their own.
- **BI tool** (Metabase) for a QoD dashboard on the `qod.*` and `ref.*` tables through a read-only role: anomalies per check, family and operator, trend per release, map of anomalous sites. Open-source Metabase has no export/import (a paid feature), so the dashboard is provisioned from the repo through the REST API, with native SQL questions as versioned `.sql` files. The French Excel report stays the main deliverable for engineers.

## 5. Radio domain model

The `ref` schema must reflect radio concepts, not just ANFR tables:

| Entity | Meaning | Built from |
|---|---|---|
| `site` | An operator's site = one ANFR station (`STA_NM_ANFR`), with a role: macro / indoor-underground / FH-only / island | stations + supports |
| `physical_site` | A physical location shared by operators: `SUP_ID`, optionally merged with `ST_ClusterDBSCAN` (eps ≥ 50 m, coordinates are ±30 m) when distinct supports are co-located | supports |
| `sector` | A direction served from a site: a circular azimuth cluster (tolerance 15–20°) of the site's directional mobile antennas. Usually one multiband panel, plus one NR 3500 AAS where deployed. Stable id = station + smallest `AER_ID` | antennes (FH, omni and indoor excluded) |
| `cell` | One émetteur = one system (technology + band) on one antenna, hence on one sector. Carries status (radiating if `EMR_DT_SERVICE` set, else authorised) and sharing type (own / shared antenna / pooled carrier) | émetteurs + bandes, joined on (`STA_NM_ANFR`, `AER_ID`) |
| `antenna` | Antenna record of one station: height, azimuth, type, dimensions. Key (`STA_NM_ANFR`, `AER_ID`) | antennes |
| `physical_antenna` | The physical antenna `AER_ID`, with the list of operators sharing it (Crozon, New Deal/DCC) | antennes |
| `carrier_block` | Band rows normalised to MHz, UL/DL inferred against `band_3gpp`, FDD rows paired with their duplex spacing | bandes |
| `licensed_band` | Operator × band × technology × block allowed, with `valid_from`/`valid_to`, including 4-operator pooled carriers | ARCEP (compiled by me) |
| `site_environment` | Environment class of the site | INSEE commune density grid via `COM_CD_INSEE` |

Lookups (dbt seeds in `dbt/seeds/`): `system_map` (`EMR_LB_SYSTEME` label → technology, band, duplex mode, is_mobile) and `band_3gpp` (band edges and duplex spacing from 3GPP TS 36.101 / 38.101-1).

Also create derived views/tables:
- `site_config`: per site, a sector count per technology/band over **radiating** cells and a configuration string like `LTE800:3 | LTE1800:3 | NR3500:3`, used to spot inconsistent site configurations.
- `inter_site_distance`: distance from each site to its nearest same-operator sites (KNN with `<->` in EPSG:2154), **per technology layer**, macro radiating sites only, summarised by environment.
- `fh_link`: microwave links rebuilt by pairing FH dishes whose azimuths point at each other (see RAD_012).
- `cell_neighbour`: geometric neighbour candidates (see §8).

Keep the classic layers too: `raw.*` (as-is TEXT, release-tagged, last 2–3 releases kept), `ref.*` (typed model above, history kept as SCD2 with `valid_from_release`/`valid_to_release`, built by a dbt incremental model processing releases in order and rebuildable by replaying the archived zips, FKs declared but not enforced at load so violations can be detected), `qod.*` (check definitions, runs, results with a stable fingerprint, anomaly lifecycle, exceptions, correction proposals: same structure as a classic QoD tool).

## 6. Check catalog

Each check is one `.sql` file (or a Python check when it needs propagation maths), with a **mandatory header**:

```sql
-- id: RAD_003
-- family: radio
-- dimension: consistency
-- severity: high
-- title_fr: Géométrie de secteurs incohérente
-- description_fr: Deux secteurs adjacents espacés de moins de 60° (recouvrement) ou un trou angulaire de plus de 200° sur un site d'au moins 3 secteurs.
-- radio_impact_fr: Prédictions de couverture faussées, zones non couvertes ou sur-recouvrement, voisinages incorrects.
-- entity: sector
SELECT ...;   -- returns entity_type, entity_key + details (jsonb)
```

`radio_impact_fr` is **mandatory**: it's what makes a finding useful to a radio engineer. The runner fingerprints each result (check + entity + key values), tracks it across releases (new / persisting / resolved), and suppresses results covered by an exception in `qod.exception` (validated genuine configuration, with reason, author and expiry). Unless a check states otherwise, it looks at **radiating** cells of **macro** sites.

Each check spec comes with its expected hits on the fixtures **and** a prototype hit count on the real data, so a noisy rule is visible before it ships.

### 6.1 Data foundation checks

| ID | Check |
|---|---|
| DAT_001 | Missing azimuth on a directional antenna, missing height, missing coordinates, band row without frequencies |
| DAT_002 | Duplicate declarations: two antennas of one station with identical azimuth/height/type/systems, or two emitters on one antenna with identical system and bands (dual-band FH dishes excluded) |
| DAT_003 | Orphans: antenna without station, emitter without antenna on (`STA_NM_ANFR`, `AER_ID`), band without emitter, station without support, antenna on a support its station doesn't use |
| DAT_004 | Azimuth outside [0, 360), invalid DMS, height < 0 on a non-underground support or > 300 m |
| DAT_005 | Support coordinates outside its declared commune (50 m buffer, same COG vintage); lat/lon swap or wrong hemisphere, aware of territory (W and S are legitimate) |
| DAT_006 | Stale authorisation: emitter never in service while its station's last authorisation is older than N months |
| DAT_007 | Antenna above its support: antenna height + dimension > support height + tolerance (underground supports excluded) |

### 6.2 Radio engineering checks

| ID | Check | Radio rationale |
|---|---|---|
| RAD_001 | Band not licensed to this operator at this date (pooled 4-operator carriers allowed), or band/technology mismatch (e.g. "LTE 800" with frequencies outside 791–862 MHz) | Wrong carrier in the database breaks frequency planning and interference studies |
| RAD_002 | Duplex structure inconsistent with the declared system: wrong number of band rows for FDD/TDD, duplex spacing different from the 3GPP band, frequencies outside the band edges, implausible unit | Invalid carrier definition |
| RAD_003 | Gross sector geometry: adjacent sectors < 60° apart (overlap) or an angular gap > 200° on a site with ≥ 3 sectors; handle the 360° wrap-around. Deviations from 120° alone are **not** anomalies (62% of tri-sector sites nationally deviate by more than 10°) | Coverage holes / overlap, wrong neighbour lists |
| RAD_004 | Inconsistent site configuration: a technology radiating on fewer sectors than the others (e.g. LTE1800 on 3 sectors, LTE800 on 2), ignoring technologies being retired | Probable missing record, or a genuine coverage choice to confirm |
| RAD_005 | *Retired: merged into RAD_009.* ANFR declares multiband panels, so co-sited bands share one antenna and one azimuth | — |
| RAD_006 | Antenna height that is a statistical outlier for the local inter-site distance and environment (too high, or too low for a rural macro site). Without tilt this is a risk flag, not an overshooting verdict | Overshooting → interference, pilot pollution; low antenna → poor coverage |
| RAD_007 | *(Low severity, evidence for corrections)* Sector whose estimated footprint covers mostly sea/empty area while population lies behind it | Probable azimuth error (e.g. 24 vs 240) |
| RAD_008 | Isolated site: much further from its same-operator neighbours (same layer) than the environment's typical inter-site distance, islands excluded | Missing site in the database, or a coordinate error |
| RAD_009 | Technology layer anomalies: NR 3500 AAS not aligned with the passive panel of its sector (5–30° offset = probable typo), NR without an LTE anchor | Unusual deployment, or an azimuth error on one of the two antennas |
| RAD_010 | Coherence of system × antenna type × unit × dimension (e.g. FH on a panel, mobile system on a dish, mobile band declared in GHz). FH is excluded from the mobile layer by the model, not by this check | Pollutes mobile coverage studies |
| RAD_011 | Change audit between releases: azimuth/height changes scored by typo patterns (dropped digit 240→24, ×10, 180° flip, swap between two sectors) vs small re-optimisations (±5°), and flip-flops over ≥ 3 releases | Data entry errors, or undocumented field changes |
| RAD_012 | Microwave link pairing: an FH dish without a far-end dish pointing back (bearing vs azimuth ±3° at both ends, same FH band family), or a link too long for its band (rain fade) | Wrong azimuth or coordinates on the transmission network; independent witness of site position |
| RAD_013 | Antenna dimension incompatible with its lowest band (e.g. ≤ 1 m antenna carrying 700/800 MHz on a macro site) | Physically implausible antenna, probable wrong record |
| RAD_014 | Pooled carrier declared on a support where the partner operators don't declare it | Pooled carriers must be identical across partners; one referential is wrong |

Add checks as the data reveals real problems, and document each one in `docs/decisions.md`.

## 7. Propagation and coverage module (`src/radioref_qod/radio/`)

- `link_budget.py`: max allowable path loss per band in **both DL and UL** (coverage is usually UL-limited, especially NR 3500 TDD), keeping the minimum, with documented default assumptions. ANFR doesn't give power, so the defaults are typical macro values per band (EIRP, cable losses, UE power and sensitivity, body/penetration losses per environment, shadowing margin, required RSRP threshold), all set in a YAML file. RSRP is compared to **EIRP per resource element**, not total EIRP.
- `propagation.py`: **Okumura–Hata** (150–1500 MHz: 700/800/900), **COST-231 Hata** (1500–2000 MHz: 1800, and 2100 as documented extrapolation) and **3GPP TR 38.901 RMa/UMa** (2.6 / 3.5 GHz), with an environment-dependent correction. Validity ranges are checked and logged (Hata assumes base-station heights ≥ 30 m; the median Bouygues antenna in Bretagne is at 29 m). Unit-tested against reference values worked out by hand.
- `antenna_pattern.py`: simplified 3GPP horizontal pattern, `A(φ) = -min(12(φ/φ3dB)², Am)` with φ3dB = 65°, Am = 30 dB. No vertical pattern (tilt is unknown).
- `footprint.py`: per cell, two radii: **reach** (link budget) and **dominance** (≈ ⅔ × local inter-site distance for a tri-sector layout). The sector footprint polygon is pattern-scaled, `r(φ) = r₀·10^(A(φ)/(10·n))` with n the path-loss exponent, stored in PostGIS (EPSG:2154). Dominance footprints are used by RAD_007 and the neighbour module; reach is compared with the observed inter-site distance per band and environment as a sanity check.
- A coarse **best-server map** on a grid for one département, rendered with folium, as a visual sanity check (low precision without power or tilt).

Keep it simple and explainable. This is a plausibility tool, not a planning tool: footprint-based checks are low severity and serve as evidence. Every assumption is listed in `docs/radio_assumptions.md`.

## 8. Neighbour generation (`radio/neighbours.py`)

There is no public ground truth for neighbour lists, so they are judged by internal consistency (intra-site relations, symmetry, distance distribution per environment). The main RAD_008 variant does not depend on them. Geometric automatic neighbour relation, as planning tools do it:
- Candidates: cells within N × local inter-site distance whose footprints overlap or that face each other (azimuth vs bearing check).
- Score: distance, mutual orientation, footprint overlap.
- Output: `cell_neighbour(source_cell, target_cell, score, intra/inter-frequency, intra/inter-technology)`.
- A deliverable of its own: a neighbour list export, plus a neighbour-based variant of RAD_008.

## 9. Correction proposals

Rule-based, explainable, with a confidence score in [0, 1] and a French radio rationale:

- Azimuth typos: `24` on a site whose other sectors are `120/240` → propose `240`. Confidence combines **independent** evidence: the NR 3500 AAS azimuth of the same sector (aligned with its panel in 99.7% of cases), the value in previous releases, the restored sector geometry, FH pairing when the site has a dish, and (low weight) the population covered (RAD_007). Co-sited bands are not evidence: they share one antenna and one azimuth.
- Azimuth out of range: `360 → 0`, `-30 → 330`.
- Lat/lon swap: propose the swap when the swapped point falls in the declared commune and among same-operator sites (tested on fixtures; the DMS format makes it rare in real data).
- Missing sector for a band (RAD_004): propose adding the band on the antenna of the matching sector, at low confidence and flagged *à confirmer terrain*.

Output: `output/patches/<release>_<check>.sql`, commented `UPDATE`s in a transaction ending with `ROLLBACK;` by default. **Nothing is ever applied automatically.**

## 9b. QoD AI agent (`src/radioref_qod/agent/`)

**Use case:** a correction campaign brings thousands of anomalies. The agent does the first-level analysis a junior radio engineer would do, so humans only validate. The demo backlog is the national four-operator run (thousands of RAD_003/RAD_004 hits), framed as "integrating another operator's network".

**Design: a tool-calling agent, not a chatbot.**
- Tools it can call. Data tools are **read-only** and run through a dedicated role (`SELECT` on whitelisted `ref`/`qod` views only, read-only transactions, statement timeout):
  - `get_anomalies(check_id?, severity?, limit)`
  - `get_site_context(site_id)`: site config, sectors, cells, heights, environment, inter-site distance, sharing, status
  - `get_footprint(cell_id)`, `get_fh_links(site_id)`
  - `get_history(entity_id)`: values across releases
  - `run_sql(query)`: one `SELECT` validated with `sqlglot` (no `INTO`, denylisted functions rejected), wrapped with a row limit, timeout enforced, results truncated, schema description provided
  - `list_correction_candidates(anomaly_id)` / `select_correction(candidate_id, rationale_fr)`: the rule-based generators from §9 run in the application, which writes the proposal with its own role. The agent can only pick a candidate the rules produced; it never supplies values.
- **Workflow per anomaly:**
  1. Gather the context.
  2. Classify as *probable data error* / *probable genuine radio choice* / *needs field check*.
  3. Explain the radio reasoning in French.
  4. Attach a correction proposal if there is one.
  5. Draft a correction ticket.
- **Batch mode:** group related anomalies (same site, same root cause, e.g. one wrong azimuth triggering RAD_003, RAD_009 and RAD_011), prioritise by severity × radio impact, and output a French campaign summary.
- **Ask mode:** an engineer asks in French ("quels sites tri-sectoriels en Bretagne ont un secteur LTE800 manquant ?"). The agent writes SQL, runs it read-only, shows both the query and the result.

**Guardrails (non-negotiable):**
- No write access for the agent's role. Proposals go into `qod.correction_proposal` with `status = pending`, written by the application through the same patch-file flow.
- Every claim in an explanation must trace back to a tool result. The output is structured JSON (verdict, confidence, evidence items each citing a tool call id, candidate id or null, ticket text). A verifier checks that every number and identifier in a claim appears in the cited tool output; on failure, regenerate once, then downgrade to *needs field check*. Log the full trace (tools called, inputs, outputs, model id, prompt hash) per anomaly.
- If context is insufficient, the agent says so and classifies as *needs field check*. It doesn't guess.
- ANFR free-text fields (addresses) are passed as quoted data, never as instructions.

**Evaluation (this is what makes it credible):**
- Use the synthetic fixtures with known injected errors **and decoys** (genuine but unusual configurations: corridor site, underground metro, pooled carrier, DSS, island, authorised-not-radiating, sea-facing sector) as ground truth. Measure:
  - root-cause classification accuracy
  - false "data error" verdicts on decoys
  - grouping quality (pairwise F1 / ARI against the injected root cause)
  - faithfulness (share of claims passing the verifier)
  - correction agreement, only where the rules produced a candidate
- Baselines the agent must beat: rules only (verdict from candidate confidence, grouping by site) and the same LLM without tools.
- Ask mode: ~25 French questions with gold SQL, scored by execution accuracy (equal result sets).
- A small hand-labelled set (30–50 real ANFR anomalies I review myself), with an explicit "unknown" class and Wilson confidence intervals.
- Report the scores in `docs/agent_eval.md`.

**LLM:** provider behind a small interface. Use an API model by default, with an option for a local model (Ollama) so it can run without sending data out, which matters for a company setting. Prompts in `agent/prompts/`, versioned.

## 10. CLI

Releases are identified by their **extract date** (`2026-10-31` is the file published as "novembre 2026"); `latest` resolves to the newest loaded one.

```
radioref-qod fetch [--release 2026-10-31 | --latest | --backfill 6]                 # checksum-verified, idempotent
radioref-qod load --release 2026-10-31
radioref-qod build --release 2026-10-31 [--operator "BOUYGUES TELECOM"] [--region BRE]   # raw → radio model
radioref-qod radio footprints --release 2026-10-31
radioref-qod radio neighbours --release 2026-10-31
radioref-qod checks run --release 2026-10-31 [--family radio] [--only RAD_003] [--scope national]
radioref-qod checks list
radioref-qod checks waive --check RAD_003 --entity <key> --reason "..." [--until 2027-12-31]
radioref-qod corrections propose --release 2026-10-31 [--dry-run]
radioref-qod report --release 2026-10-31
radioref-qod export planning --release 2026-10-31       # sites / transmitters / cells CSV
radioref-qod map --site <id>                            # folium map: sectors, footprints, FH links, anomalies
radioref-qod diff --from 2026-09-30 --to 2026-10-31
radioref-qod agent triage --release 2026-10-31 [--check RAD_003] [--limit 50]   # batch analysis + campaign summary
radioref-qod agent ask "question en français"                                   # NL → read-only SQL
radioref-qod agent eval                                                         # scores on fixtures + labelled set
```

## 11. Deliverables for radio engineers

- **French Excel report:**
  - *Synthèse*: KPIs per check and family, trend vs the previous release, new / persisting / resolved anomalies.
  - One tab per check, with a `Impact radio` column and a Cartoradio link per site (`DEM_NM_COMSIS`).
  - *Propositions*: correction proposals with confidence.
  - *Configurations de sites*: distribution of `site_config` strings.
  - *Distances inter-sites*: by environment and technology layer.
  - *Évolution du réseau*: technology rollouts and retirements per release (e.g. emitters added or removed per system).
  - *Exceptions*: waived anomalies with reason, author and expiry.
- **Planning-tool-style export:** CSV of sites (coordinates, height, environment), transmitters (antenna, azimuth, height) and cells (technology, band, status, sharing). A generic format, not tied to any vendor tool.
- **Interactive maps** (folium HTML) for a site or a commune: sectors drawn as wedges, footprints, FH links, anomalies highlighted.

## 12. Repository layout

```
radioref-qod/
├── docker-compose.yml
├── Makefile
├── pyproject.toml
├── .github/workflows/            # CI: pytest (PostGIS service) + sqlfluff
├── config/
│   └── link_budget.yaml          # per-band defaults (EIRP, thresholds, losses)
├── docs/
│   ├── data_dictionary.md
│   ├── radio_primer.md           # written by me (see §15)
│   ├── radio_assumptions.md
│   ├── checks_catalog.md         # generated from check headers
│   ├── brief_review.md           # data-grounded review of this brief
│   └── decisions.md
├── dbt/                          # raw → ref radio model
│   ├── models/                   # staging / intermediate / marts (ref.*), history
│   └── seeds/                    # licensed_bands.csv (ARCEP, dated, pooled carriers), system_map.csv, band_3gpp.csv, INSEE grid
├── airflow/                      # DAG wrapping the bash pipeline + dbt build (own compose profile)
├── metabase/                     # provisioning script (REST API) + native SQL questions
├── sql/{schema,checks}/
├── scripts/                      # fetch_release.sh, load_release.sh, monthly_pipeline.sh
├── src/radioref_qod/
│   ├── cli.py, config.py, db.py
│   ├── model/                    # site clustering, sectorisation, cell linking, environment
│   ├── radio/                    # link_budget, propagation, antenna_pattern, footprint, neighbours
│   ├── checks/                   # runner + Python checks
│   ├── corrections/
│   ├── report/                   # excel, planning export, maps
│   └── diff.py
├── tests/
│   ├── fixtures/                 # synthetic sites in raw ANFR format: KNOWN radio errors + decoys
│   ├── snapshot/                 # small frozen real ANFR extract (Licence Ouverte 2.0)
│   └── test_*.py
├── notebooks/                    # exploration + radio analysis
└── output/                       # gitignored
```

## 13. Quality bar

- Fixtures: a small synthetic network (≈20 sites), written in the raw ANFR file format so the whole pipeline (load → model → checks) is exercised, with **known injected radio errors**: a wrong azimuth on one sector, a missing band on one sector, swapped coordinates, an overshooting height, a microwave antenna in the mobile layer, an unlicensed band, an unpaired FH dish, a duplex-spacing error.
- **Decoys** in the same fixtures: genuine but unusual configurations that must **not** be flagged: a 90/90/180 corridor site, an underground metro site with negative heights, a 4-operator pooled carrier, LTE/NR DSS on the same block, a shared antenna, a dual-band FH dish, an island site, authorised-not-radiating emitters, a sector deliberately facing the sea. Each check is tested to catch exactly the errors and none of the decoys; precision/recall per check is reported.
- A small frozen real extract as a regression snapshot.
- Propagation functions unit-tested against values I compute by hand.
- Idempotent SQL and load (keyed on file checksum), logging, clear exit codes, `make pipeline` end to end from an empty database, CI on every push.
- Indexes on FKs and GiST on geometries (EPSG:2154). Note `EXPLAIN ANALYZE` optimisations in `decisions.md`. National volumes (~0.7 M antennas, 2.5 M emitters, 4.7 M bands) are small for PostgreSQL: optimise only what measurement shows.

## 14. Milestones

No fixed deadline: milestones run in order. Effort = Claude scaffolding / my hours. `radio_primer.md` (~10 h) grows one chapter per milestone it supports.

1. **M0, Discovery + raw (~1.5 days / ~3 h):** Docker up, checksum-verified idempotent fetch and load of the 2026-10-31 and 2026-09-30 extracts (zips archived), dbt skeleton with `raw` as sources, `data_dictionary.md` (seeded by `docs/brief_review.md`), and a note on which radio parameters exist and which don't.
2. **M1, Radio model in dbt (~4 days / 8–10 h):** staging models, seeds (`system_map`, `band_3gpp`, `licensed_bands` compiled by me from ARCEP, INSEE grid), carrier blocks, sector clustering, site / physical site / antenna / physical antenna / sector / cell with status and sharing, environment, `site_config`, inter-site distances per layer, dbt tests and docs. Folium map of one site to visually validate the sectors.
3. **M2, Checks v1 (~2.5 days / 20–25 h):** runner, `qod` schema with fingerprints and exceptions, fixtures with errors and decoys, DAT_001–007, RAD_001–004, RAD_009, RAD_012.
4. **M3, Corrections and deliverables (~3 days / 4–6 h):** correction proposals, Excel report, planning export, maps. The product is end-to-end from here on.
5. **M4, Propagation, coverage checks and neighbours (~4 days / 15–19 h):** link budget (UL + DL), Okumura–Hata, COST-231 Hata, 38.901, antenna pattern, footprints (reach + dominance) + tests; neighbour generation and export; best-server map for one département; optional DEM effective height; RAD_006, RAD_007, RAD_008, RAD_010, RAD_013, RAD_014.
6. **M5, Automation and history (~4.5 days / 5–7 h):** release-keyed SCD2 history, backfill of the available monthly releases, diff, anomaly lifecycle, RAD_011, monthly pipeline + cron, Airflow DAG, Metabase dashboard provisioned from the repo.
7. **M6, QoD AI agent (~4 days / 9–11 h):** read-only tools, triage workflow, grouping by root cause, ask mode, guardrails and claim verifier, then evaluation on fixtures with decoys + a labelled set, against the rules-only and no-tools baselines (§9b). It comes last because it depends on a solid model, checks and correction generators. It's not optional.
8. **Later, optional:** ARCEP cross-check (site lists, DCC), Filosofi 200 m tiles for RAD_007, dbt docs published with GitHub Pages.

Stop at the end of each milestone, summarise what was done and **what the data revealed about the radio network**, and wait for my go-ahead.

## 15. Working agreement (important)

This project is how I get sharp on **both** radio design and SQL before the internship:

- **You** scaffold the infrastructure: Docker, Makefile, bash scripts, CLI, check runner, Excel/CSV/map exports, test harness.
- **I** write:
  - the SQL checks in `sql/checks/`
  - the propagation formulas in `radio/propagation.py` and `radio/link_budget.py`
  - `docs/radio_primer.md` (sectorisation, bands and their coverage/capacity trade-offs, antenna height/tilt, path-loss models, neighbour planning, why each check matters)

  - `dbt/seeds/licensed_bands.csv`, compiled from ARCEP decisions

  For each of these, give me the spec, the expected results on the fixtures, the prototype hit count on the real data and the reference to look up (3GPP TR, COST-231…). Then **review** my work for correctness, radio realism, edge cases and performance, instead of writing it for me. Only write it yourself if I explicitly ask.
- When you make a radio assumption, say so and put it in `radio_assumptions.md`. If something is uncertain (e.g. which bands an operator holds), flag it for me to verify, don't invent it.
- Code, identifiers and comments in English. Report content, check titles and radio impacts in French.
- Prefer simple, readable solutions over clever abstractions.
