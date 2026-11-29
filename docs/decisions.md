# Decisions

Short records of design decisions: context, decision, consequence. Newest last.

## D001 — Release key is the extract date (M0)
**Context:**
- data.gouv titles a release by its publication month ("novembre 2026"), but the file holds an extract taken on another day (`20261031-…`).
- 33 extracts are not dated at month end, and one month has two extracts.

**Decision:** `release_id` = extract date (`date`) from the file name. The CLI and scripts take `YYYY-MM-DD`.

**Consequence:**
- Diffs and stability checks compare consecutive releases, not calendar months.
- Only standard file names are resolved automatically; irregular names are listed, not guessed.

## D002 — Raw layer: TEXT columns, COPY in TEXT format, one partition per release (M0)
**Context:**
- Address fields contain literal double quotes (e.g. `L"EUROPE`, `"LA BOISNIÈRE" - …`) that a CSV-mode COPY would misread.
- A failed monthly load must never leave a half-loaded release.

**Decision:**
- Raw columns are all TEXT, as delivered.
- COPY uses `FORMAT text, DELIMITER ';', NULL ''`; literal backslashes are escaped first.
- Each raw table is list-partitioned by `release_id`. The loader builds a standalone table per file, copies, asserts the row count, and attaches it as a partition, in one transaction.

**Consequence:**
- A release is either fully present or absent. Reloading swaps partitions atomically, and dropping a release drops its partitions.
- Parsing (decimal comma, DMS, units, dates) belongs to the dbt staging models.

## D003 — The raw DDL is the single source of truth for the file layout (M0)
**Decision:** the loader compares each file's header (lower-cased) with the raw table's columns, in order, and refuses the release on any difference.

**Consequence:** a schema change by ANFR stops the pipeline with an explicit message instead of loading shifted columns. Releases before 2019-08 (older layout) are refused until M5 decides how to map them.

## D004 — Idempotent fetch and load keyed on checksums (M0)
**Decision:**
- Fetch keeps zips in `data/archive/<release_id>/` with `release.json` and a `SHA256SUMS` covering all three files. It verifies data.gouv's SHA-1 when published.
- Fetch skips a release only if the archive verifies **and** data.gouv still lists the same zips (URL, SHA-1, size). A republished file is downloaded again.
- Fetch stages into a temporary directory under `data/archive/` and publishes it with a rename, so an archive is complete or absent. `load --latest` only considers archives with a `SHA256SUMS`.
- Fetch and load take a lock on the data directory (`flock`), so they never run at the same time.
- Load skips a release already in `meta.release` with the same SHA-256 unless `--force` is given.
- Zips are refused before expansion if their directory announces more than 50 entries or 4 GiB.

**Consequence:**
- The monthly pipeline can be re-run safely.
- The archive (65 MB per release) allows rebuilding history by replay, so raw only needs to keep recent releases in the database.
- Retention (dropping old raw partitions, pruning the archive) is not automated yet: it belongs to M5 with the history model.

## D005 — dbt tests guard transform invariants; data findings belong to QoD checks (M0)
**Context:** on its first run, the source tests found exact duplicate support rows and emitters without a system label in the ANFR data.

**Decision:**
- Tests on keys and identifiers the model relies on are errors.
- Tests that fail on genuine data defects are `warn` and documented, because the finding belongs to a DAT check.
- Staging models then enforce their own keys as errors (e.g. after deduplication).

**Consequence:** `dbt build` fails only when the transform is broken, never because ANFR data has quality problems: those are reported, not blocking.

## D006 — One configuration source: libpq variables (M0)
**Decision:**
- `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` in `.env` are used by psql, dbt (`env_var`) and Python (pydantic-settings).
- Variables already set in the environment take precedence over `.env`.
- `.env` is read by `scripts/lib.sh` (scripts, and `scripts/env.sh` for psql and dbt in the Makefile), by pydantic-settings, and by docker compose. The Makefile does not include it, because make would let it override the environment and would interpret `$` and `#` in values.
- `make env` creates `.env` with a random `PGPASSWORD`.

**Consequence:** no duplicated connection settings, and any run can be pointed elsewhere by exporting variables (e.g. `RADIOREF_DATA_DIR` for tests, `PGSSLMODE=verify-full` for a remote database).

## D007: the radio model is built for every loaded release (M1)
**Context:**
- M2 stability checks compare consecutive releases.
- The SCD2 history (`valid_from_release` / `valid_to_release`) is planned for M5.

**Decision:**
- Every staging and ref model keeps `release_id` and is rebuilt in full for all releases present in `raw` (2–3 by design).
- The scope of `ref.*` is the four mobile operators (`ADM_ID` 6, 23, 137, 240) in metropolitan France. Staging keeps every operator.

**Consequence:**
- Comparing releases is a join on `release_id`.
- Build time grows linearly with the number of loaded releases: about 8 minutes for two releases nationally, tests included. M5 replaces this with an incremental history.

## D008: dbt layering, schemas and statistics (M1)
**Decision:**

| Layer | Schema | Materialisation | Role |
|---|---|---|---|
| `staging` | `staging` | tables | typed, deduplicated copies of `raw` |
| `intermediate` | `staging` | tables | building blocks of the model |
| `marts` | `ref` | tables | the radio model |
| seeds | `seeds` | tables | lookups |

- Every table gets `ANALYZE` in a post-hook.
- Every table gets indexes on its keys, and a GiST index on its geometry.
- `dbt_utils` provides the generic tests.

**Context:**
- Without fresh statistics, PostgreSQL estimated 65 rows for a join returning 4.6 M rows, and `ref.cell` ran for more than 10 minutes. With `ANALYZE`, and the pooled-carrier detection moved to `int_cell_blocks`, it takes seconds.

**Consequence:** a full build for two releases takes about 8 minutes, half of it in the nearest-neighbour search (`ref.inter_site_distance`, 1.4 M lookups) and the band matching (`int_carrier_blocks`). Every model can be queried directly in DBeaver.

## D009: sector clustering by azimuth gap, tolerance 15° (M1)
**Context:**
- ANFR has no sector entity.
- One antenna record is usually a multiband panel, and NR 3500 adds a steerable-beam antenna (AAS) next to it.

**Decision:**
- **Which antennas:** the directional mobile antennas of one station.
- **Clustering:** by azimuth with single linkage. A new sector starts where the gap to the previous azimuth exceeds `sector_azimuth_tolerance_deg` (15°), and the last cluster joins the first across north.
- **Sector ID:** `sector_id` = station + smallest `AER_ID` of the sector.

**Sensitivity (2026-10-31, four operators, share of sectorised stations):** see the M1 walkthrough. The tolerance changes the result for very few stations, because the antennas of one sector almost always declare the same azimuth (median spread 0°).

**Consequence:**
- RAD_003 and RAD_004 work on these sectors.
- RAD_009 reads `aas_offset_deg`.
- A mistyped azimuth creates an extra one-antenna sector. That is exactly what those checks look for.

## D010: `qod` schema, fingerprints and exceptions (M2)
**Context:**
- Findings must be comparable across releases, so M5 can track them as new, persisting or resolved.
- A genuine configuration, once validated, must stop being reported, without its evidence being deleted.

**Decision:** five tables in `sql/schema/004_qod.sql`.

| Table | Content |
|---|---|
| `check_def` | upserted from the headers on every run |
| `run` | one row per run |
| `check_run` | one row per check of a run: status, counts, duration, error |
| `result` | the findings, with their evidence |
| `exception` | the waived findings |

- **Fingerprint:** `md5(check_id | entity_type | entity_key)`, with no release and no details in it. Entity keys are therefore release-independent ids: `sta_nm_anfr:aer_id`, `emr_id`, `sup_id`, and so on.
- **Exceptions:** an exception matches on the fingerprint and has an optional `valid_until`. A covered result is kept and marked with its `exception_id`, never deleted.

**Consequence:**
- The lifecycle (M5) is a comparison of fingerprints between the runs of two releases.
- Correction proposals (M3) get their own table later.

## D011: the check contract (M2)
**Context:**
- The checks are written by hand (brief §15) and must also run as is in a SQL editor.
- The runner has to trust them without reading them.

**Decision:**
- **One file per check:** `sql/checks/<ID>.sql`, a header of `-- key: value` lines with eight mandatory keys, then one SELECT.
- **Result columns:** exactly `entity_type`, `entity_key` and `details` (jsonb), one row per entity.
- **Release:** the release under check comes from the `qod.release_id` setting, read by the SQL function `qod.release_id()`. The runner sets it per check; in an editor, run `set qod.release_id = '…';` first.
- **Execution:** the runner executes each check in a read-only transaction with a statement timeout (600 s). It rejects:
  - other result columns;
  - null keys;
  - duplicate keys.
- **Failures:** a failing check is recorded as `error`, and the run continues; the run status is then `partial`.

**Consequence:**
- A check cannot write, and cannot hang the run.
- `checks validate` lints the headers without a database (CI). `docs/checks_catalog.md` is generated from the headers.

## D012: superseded licence layouts are a separate check, RAD_015 (M2)
**Context:**
- Checked against the dated ARCEP licences, about 52,000 sites declare blocks that were licensed and have since been reassigned:
  - the 900 MHz layout before 08/02/2025, at Bouygues and Orange;
  - SFR's 2100 MHz block from before 21/08/2021;
  - the B33 UMTS TDD blocks.
- In RAD_001 they would drown the few hundred blocks that were never licensed.

**Decision:**
- **RAD_001** (high severity) keeps:
  - blocks covered by no licence of the operator, current or expired;
  - blocks in another 3GPP band than the system's.
- **RAD_015** (medium severity), "déclaration sur un ancien plan de fréquences", reports per site the blocks covered by an expired licence and by no current one.
- **UMTS on B33** is how ANFR labels the former UMTS TDD licences (assumption A6), not a band mismatch. Those blocks go to RAD_015.

**Consequence:**
- RAD_015's 900 MHz findings need a radio engineer's confirmation: the old edges may still be in use during a transition.
- RAD_001 then reports a short list worth reading in full.

## D013: fixtures run through the real loader, into a separate database (M2)
**Context:**
- Each check must be measured on known errors and on decoys, genuine-but-unusual configurations (brief §13).
- Synthetic rows inserted straight into `ref.*` would test the checks, but not the loader and the model they depend on.

**Decision:**
- **The network:** `tests/fixtures/network.py` declares a small network as data, with each error's expected hit and the decoys:
  - 36 stations in real Bretagne communes;
  - one planted error per site.
- **The release:** `tests/fixtures/build.py` writes it as an ANFR release:
  - the nine `SUP_*.txt` files, zipped;
  - `SHA256SUMS` and `release.json`;
  - `expected.json`.
- **The pipeline:** `make fixtures` takes the release, in the database `radioref_fixtures`, through:
  1. `scripts/load_release.sh`;
  2. `dbt build`;
  3. the Bretagne commune contours;
  4. the check runner.
- **The score:** `make test-fixtures` compares each check's results with the expected hits. It fails on any miss, any unexpected hit or any decoy hit, and writes precision and recall to `output/checks_quality.md`.
- **CI:** runs the same job against a PostGIS service.

**Consequence:**
- Every fixture run also exercises the raw load and the whole dbt model.
- Adding a check means adding its errors and decoys to the network.

## D014: commune contours from Etalab GeoJSON (M2)
**Context:** DAT_005 needs commune polygons of the same COG vintage as the INSEE seeds (2026). The IGN source is not directly usable:
- the IGN ADMIN EXPRESS COG GeoPackage comes as a 238 MB `.7z`, and the stack has no extractor;
- PostGIS 3.5's `ST_FromFlatGeobuf` crashed (segfault) on the 456 MB FlatGeobuf edition;
- adding a GDAL binding as a dependency was not accepted.

**Decision:**
- **Source:** Etalab's "contours administratifs" 2026 (derived from ADMIN EXPRESS COG), communes simplified to 5 m, in GeoJSON. 5 m is well below the 50 m buffer and the ~30 m ANFR precision.
- **Loading:** the Python standard library reads the file, and PostGIS takes the geometry with `ST_GeomFromGeoJSON`. `geo.commune` gets a GiST index in Lambert-93.
- **Integrity:** the file is pinned by its SHA-256 and cached in `data/geo/`.

**Consequence:**
- `make geo-communes` takes 40 s and adds no dependency.
- The Paris, Lyon and Marseille arrondissements are included as their own contours.
