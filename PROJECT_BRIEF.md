# RadioRef QoD — Project brief for Claude Code

## 1. Context

I'm an engineering student at INPT (telecom/networks background: LTE, 5G NR, radio propagation; plus ML/MLOps and data engineering). In February 2027 I start a 6-month internship in a **radio network design (conception radio) team** at a mobile operator's engineering subsidiary. My internship topic is:

> *Qualité des données des référentiels de conception radio : détection, correction et automatisation des contrôles.*

In practice the role is **radio engineering expressed through SQL, Python and scripting**. The reference databases describe the radio network: sites, supports, antennas, azimuths, heights, frequency bands, technologies, equipment. A data error there is a radio problem. A wrong azimuth breaks coverage predictions, neighbour plans and interference studies in the planning tool.

This project is a **public-data rehearsal** of that internship: a toolkit that understands the radio network in an ANFR-style reference database, detects what is wrong with it **from a radio engineering point of view**, and proposes corrections.

**Balance:** this is a radio project first. The data stack (SQL, Python, bash) is the means, not the goal. Every check must have a **radio justification** (what goes wrong in the network or in planning studies if this error stays).

**Hard constraint:** use only public data (ANFR, ARCEP, INSEE, IGN). No company data, names or internal tools. The repo will be public on GitHub.

## 2. Data sources

**Main: ANFR, *Données sur les installations radioélectriques de plus de 5 watts*.** Data.gouv.fr dataset id `551d4ff3c751df55da0cd89f`, API `https://www.data.gouv.fr/api/1/datasets/551d4ff3c751df55da0cd89f/`. Monthly zip (~60 MB) of delimited text files, roughly:

- supports: physical structures (pylon, rooftop, water tower…), coordinates, height, nature, owner
- stations: one per operator per support
- émetteurs: transmitters, each with a system/technology (GSM 900, UMTS 2100, LTE 800, LTE 1800, NR 3500…)
- antennes: type, height, **azimuth**, dimensions
- bandes: frequency ranges per transmitter
- lookup tables: support nature, owners, operators, antenna types, systems

**Supporting sources (public):**
- ARCEP: frequency allocations per operator and band, used to build the `licensed_band` lookup. Verify the bands against ARCEP, don't hard-code from memory.
- INSEE gridded population (Filosofi 200 m tiles) or a land-cover dataset, used to classify each site's environment as dense urban, urban, suburban or rural.
- IGN Admin Express or geo.api.gouv.fr: commune polygons.
- Optional: ANFR's *Données sur les réseaux mobiles* as a cross-check.

**Do not assume the schema.** First, download one release, inspect the real files (delimiter, encoding, which is probably latin-1, column names, coordinate format, which is probably degrees/minutes/seconds plus hemisphere) and write `docs/data_dictionary.md`. Also note which radio parameters ANFR **does not** provide (e.g. tilt, power, PCI) so we don't pretend otherwise.

Development scope: **one operator (Bouygues Telecom), one region (Bretagne)**. The pipeline must scale to the whole country.

## 3. Goals

1. **Rebuild the radio network view** from raw ANFR records: site → sector → cell (technology + band), with antenna orientation, height and environment.
2. **Radio-aware quality checks** (sectorisation, band/technology consistency, antenna height vs inter-site distance, coverage plausibility), alongside the basic data checks (completeness, integrity, duplicates).
3. **Propagation and coverage module:** link budget plus an empirical path-loss model to estimate each sector's theoretical footprint and use it in the checks.
4. **Geometric neighbour generation:** build automatic neighbour candidates per cell (the way a planning tool does), and use them to flag radio inconsistencies.
5. **Explainable correction proposals** as reviewable SQL, never applied automatically.
6. **French Excel report** for radio engineers, plus a **planning-tool-style export** (sites / transmitters / cells CSV).
7. **Monthly automation and history** (bash + cron, diff between releases).
8. **QoD AI agent** that helps an engineer absorb a large anomaly backlog (e.g. after integrating another operator's network): it triages, investigates, explains in radio terms and drafts corrections, with a human validating everything.

## 4. Tech stack (fixed)

- PostgreSQL 16 + PostGIS (Docker Compose)
- Python 3.11+: `psycopg` (v3), `pandas`, `numpy`, `geopandas`/`shapely`, `openpyxl`, `typer`, `pydantic-settings`, `logging`, `pytest`, `folium` (sector maps for inspection)
- Bash (`curl`, `unzip`, `psql \copy`), cron
- `Makefile` as the single entry point
- **Allowed when they earn their place:**
  - **dbt** (dbt-postgres) for the raw → ref radio model transforms (models, docs, lineage). The QoD checks stay as plain `.sql` files run by the Python runner. The runner owns the check headers, `radio_impact_fr` and the `qod.*` history, and writing the checks as raw SQL is the SQL practice I want.
  - **Orchestrator** (Airflow) for the monthly pipeline, *on top of* the bash scripts, not replacing them. `monthly_pipeline.sh` + cron must still work on their own.
  - **BI tool** (Metabase) for a QoD dashboard on the `qod.*` tables: anomalies per check and family, trend per release, map of anomalous sites. The French Excel report stays the main deliverable for engineers.
  - **Notebooks** in `notebooks/` for exploration and radio analysis (inter-site distance distributions, site configuration stats, propagation sanity checks). Reusable logic still goes into `src/`.

## 5. Radio domain model

The `ref` schema must reflect radio concepts, not just ANFR tables:

| Entity | Meaning | Built from |
|---|---|---|
| `site` | A physical location hosting radio equipment for one operator (may span several ANFR supports a few metres apart) | supports + stations, clustered with `ST_ClusterDBSCAN` |
| `sector` | A direction served from a site, grouping all antennas pointing roughly the same way (± tolerance) across technologies | antennes, clustered by azimuth per site |
| `cell` | One technology + band on one sector (e.g. LTE 800 sector 2) | émetteurs + bandes, linked to their antenna/sector |
| `antenna` | Physical antenna: height, azimuth, type, dimensions | antennes |
| `licensed_band` | Operator × band × technology allowed (lookup) | ARCEP |
| `site_environment` | Dense urban / urban / suburban / rural | INSEE grid around the site |

Also create derived views/tables:
- `site_config`: per site, a sector count per technology/band and a configuration string like `LTE800:3 | LTE1800:3 | NR3500:3`, used to spot inconsistent site configurations.
- `inter_site_distance`: distance from each site to its nearest same-operator sites (KNN with `<->`), summarised by environment.
- `cell_neighbour`: geometric neighbour candidates (see §8).

Keep the classic layers too: `raw.*` (as-is, release-tagged), `ref.*` (typed model above, FKs declared but not enforced at load so violations can be detected), `qod.*` (check definitions, runs, results, correction proposals: same structure as a classic QoD tool).

## 6. Check catalog

Each check is one `.sql` file (or a Python check when it needs propagation maths), with a **mandatory header**:

```sql
-- id: RAD_003
-- family: radio
-- dimension: consistency
-- severity: high
-- title_fr: Espacement anormal des azimuts entre secteurs
-- description_fr: Un site tri-sectoriel a normalement des azimuts espacés d'environ 120°.
-- radio_impact_fr: Prédictions de couverture faussées, zones non couvertes ou sur-recouvrement, voisinages incorrects.
-- entity: sector
SELECT ...;   -- returns entity_id + details (jsonb)
```

`radio_impact_fr` is **mandatory**: it's what makes a finding useful to a radio engineer.

### 6.1 Data foundation checks

| ID | Check |
|---|---|
| DAT_001 | Missing azimuth / height / coordinates |
| DAT_002 | Duplicate station ids |
| DAT_003 | Orphans: antenna without station, transmitter/band without parent |
| DAT_004 | Azimuth outside [0, 360), height < 0 or > 300 m |
| DAT_005 | Support coordinates outside its declared commune; lat/lon swap or wrong hemisphere |

### 6.2 Radio engineering checks

| ID | Check | Radio rationale |
|---|---|---|
| RAD_001 | Band not licensed to this operator, or band/technology mismatch (e.g. "LTE 800" with frequencies outside 791–862 MHz) | Wrong carrier in the database breaks frequency planning and interference studies |
| RAD_002 | Frequency range inconsistent with the declared system (DL/UL direction swapped, bandwidth not a standard channel width) | Invalid carrier definition |
| RAD_003 | Abnormal azimuth spacing between sectors of a site (expected ~120° for tri-sector, ~90° for 4, ~180° for 2; handle the 360° wrap-around) | Coverage holes / overlap, wrong neighbour lists |
| RAD_004 | Inconsistent site configuration: a technology present on fewer sectors than the others (e.g. LTE1800 on 3 sectors, LTE800 on 2) | Probable missing record, or a genuine coverage choice to confirm |
| RAD_005 | Co-sited antennas for different bands in the same sector with azimuths differing by more than X° (when they're probably shared multiband antennas) | One of the azimuths is probably wrong |
| RAD_006 | Antenna height too high for the local inter-site distance and environment (overshooting risk), or too low for a rural macro site | Overshooting → interference, pilot pollution; low antenna → poor coverage |
| RAD_007 | Sector pointing towards nothing useful: the estimated footprint covers mostly sea/empty area while population lies behind it (uses the environment grid) | Probable azimuth error (e.g. 24 vs 240) |
| RAD_008 | Isolated cell: a cell with no geometric neighbour candidates at a plausible distance, or a site much further from its neighbours than the environment's typical inter-site distance | Missing site in the database, or a coordinate error |
| RAD_009 | Technology layer anomalies: NR 3500 sectors not aligned with the LTE sectors of the same site (when co-located), LTE layer missing where NR exists | Unusual deployment, to confirm |
| RAD_010 | Microwave link (faisceau hertzien) or non-mobile antenna mixed into the mobile layer (detected from system, dimensions, type) | Pollutes mobile coverage studies |
| RAD_011 | Unstable radio parameters between releases (azimuth or height flip-flopping month to month) | Data entry errors, or undocumented field changes |

Add checks as the data reveals real problems, and document each one in `docs/decisions.md`.

## 7. Propagation and coverage module (`src/radioref_qod/radio/`)

- `link_budget.py`: EIRP → max allowable path loss per band, with documented default assumptions. ANFR doesn't give power, so the defaults are typical macro values per band (EIRP, cable losses, UE sensitivity, required RSRP threshold), all set in a YAML file.
- `propagation.py`: **COST-231 Hata** (≤ 2 GHz) and **3GPP TR 38.901 UMa/RMa** (for 2.6 / 3.5 GHz), with an environment-dependent correction. Unit-tested against reference values worked out by hand.
- `antenna_pattern.py`: simplified 3GPP horizontal pattern, `A(φ) = -min(12(φ/φ3dB)², Am)` with φ3dB = 65°, Am = 30 dB.
- `footprint.py`: per cell, estimate the maximum range and build a **sector footprint polygon** (a wedge clipped by the range), stored in PostGIS. Used by RAD_006, RAD_007 and RAD_008, and by the neighbour module.
- Optional: a coarse **best-server map** on a grid for one département, rendered with folium.

Keep it simple and explainable. This is a plausibility tool, not a planning tool. Every assumption is listed in `docs/radio_assumptions.md`.

## 8. Neighbour generation (`radio/neighbours.py`)

Geometric automatic neighbour relation, as planning tools do it:
- Candidates: cells within N × local inter-site distance whose footprints overlap or that face each other (azimuth vs bearing check).
- Score: distance, mutual orientation, footprint overlap.
- Output: `cell_neighbour(source_cell, target_cell, score, intra/inter-frequency, intra/inter-technology)`.
- Used for RAD_008, and as a deliverable of its own: a neighbour list export.

## 9. Correction proposals

Rule-based, explainable, with a confidence score in [0, 1] and a French radio rationale:

- Azimuth typos: `24` on a site whose other sectors are `120/240`, with an empty footprint (RAD_007) → propose `240`. Confidence combines the restored ~120° spacing, the population covered and alignment with co-sited bands.
- Azimuth out of range: `360 → 0`, `-30 → 330`.
- Lat/lon swap: propose the swap when the swapped point falls in the declared commune and among same-operator sites.
- Missing sector for a band (RAD_004): propose the azimuth of the matching sector of the other bands, at low confidence and flagged *à confirmer terrain*.

Output: `output/patches/<release>_<check>.sql`, commented `UPDATE`s in a transaction ending with `ROLLBACK;` by default. **Nothing is ever applied automatically.**

## 9b. QoD AI agent (`src/radioref_qod/agent/`)

**Use case:** a correction campaign brings thousands of anomalies. The agent does the first-level analysis a junior radio engineer would do, so humans only validate.

**Design: a tool-calling agent, not a chatbot.**
- Tools it can call. All are **read-only** and run through a dedicated read-only Postgres role:
  - `get_anomalies(check_id?, severity?, limit)`
  - `get_site_context(site_id)`: site config, sectors, cells, heights, environment, inter-site distance
  - `get_neighbours(cell_id)`, `get_footprint(cell_id)`
  - `get_history(entity_id)`: values across releases
  - `run_sql(query)`: SELECT only, row limit and timeout enforced, schema description provided
  - `propose_correction(...)`: calls the existing rule-based generators from §9. The agent never invents values on its own.
- **Workflow per anomaly:**
  1. Gather the context.
  2. Classify as *probable data error* / *probable genuine radio choice* / *needs field check*.
  3. Explain the radio reasoning in French.
  4. Attach a correction proposal if there is one.
  5. Draft a correction ticket.
- **Batch mode:** group related anomalies (same site, same root cause, e.g. one wrong azimuth triggering RAD_003, RAD_005 and RAD_007), prioritise by severity × radio impact, and output a French campaign summary.
- **Ask mode:** an engineer asks in French ("quels sites tri-sectoriels en Bretagne ont un secteur LTE800 manquant ?"). The agent writes SQL, runs it read-only, shows both the query and the result.

**Guardrails (non-negotiable):**
- No write access. Proposals go into `qod.correction_proposal` with `status = pending`, through the same patch-file flow.
- Every claim in an explanation must trace back to a tool result. Log the full trace (tools called, inputs, outputs) per anomaly.
- If context is insufficient, the agent says so and classifies as *needs field check*. It doesn't guess.

**Evaluation (this is what makes it credible):**
- Use the synthetic fixtures with known injected errors as ground truth. Measure:
  - root-cause classification accuracy
  - whether proposed corrections match the injected truth
  - grouping quality (anomalies with the same cause grouped together)
  - false "data error" verdicts on genuine configurations
- A small hand-labelled set (~50 real ANFR anomalies I review myself).
- Report the scores in `docs/agent_eval.md` and compare against the rule-based baseline alone.

**LLM:** provider behind a small interface. Use an API model by default, with an option for a local model (Ollama) so it can run without sending data out, which matters for a company setting. Prompts in `agent/prompts/`, versioned.

## 10. CLI

```
radioref-qod load --release 2026-11
radioref-qod build --release 2026-11 [--operator "BOUYGUES TELECOM"] [--region BRE]   # raw → radio model
radioref-qod radio footprints --release 2026-11
radioref-qod radio neighbours --release 2026-11
radioref-qod checks run --release 2026-11 [--family radio] [--only RAD_003]
radioref-qod checks list
radioref-qod corrections propose --release 2026-11 [--dry-run]
radioref-qod report --release 2026-11
radioref-qod export planning --release 2026-11          # sites / transmitters / cells CSV
radioref-qod map --site <id>                            # folium map: sectors, footprints, neighbours
radioref-qod diff --from 2026-10 --to 2026-11
radioref-qod agent triage --release 2026-11 [--check RAD_003] [--limit 50]   # batch analysis + campaign summary
radioref-qod agent ask "question en français"                                # NL → read-only SQL
radioref-qod agent eval                                                      # scores on fixtures + labelled set
```

## 11. Deliverables for radio engineers

- **French Excel report:**
  - *Synthèse*: KPIs per check and family, trend vs the previous release.
  - One tab per check, with a `Impact radio` column.
  - *Propositions*: correction proposals with confidence.
  - *Configurations de sites*: distribution of `site_config` strings.
  - *Distances inter-sites*: by environment.
- **Planning-tool-style export:** CSV of sites (coordinates, height, environment), transmitters (antenna, azimuth, height) and cells (technology, band). A generic format, not tied to any vendor tool.
- **Interactive maps** (folium HTML) for a site or a commune: sectors drawn as wedges, footprints, neighbours, anomalies highlighted.

## 12. Repository layout

```
radioref-qod/
├── docker-compose.yml
├── Makefile
├── pyproject.toml
├── config/
│   ├── link_budget.yaml          # per-band defaults (EIRP, thresholds, losses)
│   └── licensed_bands.csv        # from ARCEP, with source + date
├── docs/
│   ├── data_dictionary.md
│   ├── radio_primer.md           # written by me (see §14)
│   ├── radio_assumptions.md
│   ├── checks_catalog.md         # generated from check headers
│   └── decisions.md
├── dbt/                          # optional: raw → ref radio model (replaces sql/transform if used)
├── airflow/                      # optional: DAG wrapping the bash pipeline
├── metabase/                     # optional: docker service + exported dashboard
├── sql/{schema,transform,checks}/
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
│   ├── fixtures/                 # synthetic sites with KNOWN radio errors
│   └── test_*.py
├── notebooks/                    # exploration + radio analysis
└── output/                       # gitignored
```

## 13. Quality bar

- Fixtures: a small synthetic network (≈20 sites) with **known injected radio errors**: a wrong azimuth on one sector, a missing band on one sector, swapped coordinates, an overshooting height, a microwave antenna in the mobile layer, an unlicensed band. Each check is tested to catch exactly those and nothing else.
- Propagation functions unit-tested against values I compute by hand.
- Idempotent SQL, logging, clear exit codes, `make pipeline` end to end from an empty database.
- Indexes on FKs and GiST on geometries. Note `EXPLAIN ANALYZE` optimisations in `decisions.md`.

## 14. Milestones

1. **M0, Discovery:** Docker up, fetch a release, `data_dictionary.md`, load `raw`, and a short note on which radio parameters exist and which don't.
2. **M1, Radio model:** site clustering, sectorisation, cell linking (technology/band), `licensed_band`, environment classification, `site_config`, inter-site distances. Folium map of one site to visually validate the sectors.
3. **M2, Checks v1:** runner, DAT checks, RAD_001–005 + fixtures/tests.
4. **M3, Propagation:** link budget, COST-231 Hata, 38.901, antenna pattern, footprints + tests.
5. **M4, Coverage-based checks and neighbours:** RAD_006–010, neighbour generation.
6. **M5, Corrections and deliverables:** correction proposals, Excel report, planning export, maps.
7. **M6, Automation and history:** second release, diff, RAD_011, monthly pipeline, cron.
8. **M7, QoD AI agent:** read-only tools, triage workflow, grouping by root cause, ask mode, guardrails, then evaluation on fixtures + a labelled set, with scores compared to the rule-based baseline (§9b). It comes last because it depends on a solid model, checks and correction generators. It's not optional.

Stop at the end of each milestone, summarise what was done and **what the data revealed about the radio network**, and wait for my go-ahead.

## 15. Working agreement (important)

This project is how I get sharp on **both** radio design and SQL before the internship:

- **You** scaffold the infrastructure: Docker, Makefile, bash scripts, CLI, check runner, Excel/CSV/map exports, test harness.
- **I** write:
  - the SQL checks in `sql/checks/`
  - the propagation formulas in `radio/propagation.py` and `radio/link_budget.py`
  - `docs/radio_primer.md` (sectorisation, bands and their coverage/capacity trade-offs, antenna height/tilt, path-loss models, neighbour planning, why each check matters)

  For each of these, give me the spec, the expected results on the fixtures and the reference to look up (3GPP TR, COST-231…). Then **review** my work for correctness, radio realism, edge cases and performance, instead of writing it for me. Only write it yourself if I explicitly ask.
- When you make a radio assumption, say so and put it in `radio_assumptions.md`. If something is uncertain (e.g. which bands an operator holds), flag it for me to verify, don't invent it.
- Code, identifiers and comments in English. Report content, check titles and radio impacts in French.
- Prefer simple, readable solutions over clever abstractions.
