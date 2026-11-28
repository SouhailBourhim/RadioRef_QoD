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
