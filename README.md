# RadioRef QoD

Radio-aware data quality checks on a public radio-network reference database: the
ANFR register of radio installations above 5 W. The toolkit rebuilds the mobile
network view (site → sector → cell), detects what is wrong **from a radio
engineering point of view**, and proposes explainable corrections that a human
validates.

See [PROJECT_BRIEF.md](PROJECT_BRIEF.md) for the goals and plan, and
[docs/brief_review.md](docs/brief_review.md) for the data-grounded review behind it.

## Status

- **M0, raw layer:** releases are fetched from data.gouv.fr, checksum-verified, archived and loaded as-is into PostgreSQL/PostGIS, one partition per release.
- **M1, radio model:** dbt rebuilds the network as sites, sectors and cells in `ref.*`, with antenna roles, status, sharing, environment (INSEE density grid), site configurations and inter-site distances. `make map STA=<station>` draws a site's sectors.
- **M2, checks v1 (in progress):** check runner and `qod.*` (fingerprints, exceptions), FH links rebuilt in `ref.fh_link`, commune contours in `geo.commune`, a synthetic fixture network with errors and decoys run through the real pipeline, and the specs of 14 checks in [docs/specs/checks/](docs/specs/checks/).

See [docs/data_dictionary.md](docs/data_dictionary.md) and the milestone walkthroughs in [docs/milestones/](docs/milestones/).

## Quick start

Requirements: Linux or WSL2 (the scripts use GNU coreutils and util-linux `flock`;
macOS is not supported), Docker, [uv](https://docs.astral.sh/uv/), `psql`, `curl`, `unzip`.

Database credentials in `.env` are applied by the PostGIS image only when its volume
is first created. To change them later, recreate the database with
`docker compose down -v` (this deletes it) and reload it with `make pipeline`.

```bash
make env install up schema    # .env (random password), venv, PostGIS, schemas
make releases                 # releases available on data.gouv.fr
make fetch load               # latest release -> data/archive -> raw.*
make fetch load RELEASE=2026-09-30
make dbt-build                # seeds, radio model (staging -> ref) and tests, ~8 min
make map STA=0292750008       # Folium map of one site in output/maps/
make geo-communes             # commune contours for DAT_005 (90 MB download, cached)
make checks                   # run sql/checks/*.sql on the latest release -> qod.result
make fixtures test-fixtures   # fixture network through the pipeline, checks scored
make status test test-db
```

Releases are identified by their **extract date** (`2026-10-31` is the file that
data.gouv.fr publishes as "novembre 2026").

## Layout

| Path | Content |
|---|---|
| `scripts/` | `fetch_release.sh`, `load_release.sh` (bash + curl + unzip + psql) |
| `sql/schema/` | Schemas, `meta.release`, raw tables (single source of truth for the file layout), `qod`, `geo` |
| `sql/checks/` | QoD checks, one SQL file each, with a mandatory header ([specs](docs/specs/checks/)) |
| `dbt/` | Radio model: staging, intermediate and `ref.*` marts, seeds, tests |
| `src/radioref_qod/` | Python package and `radioref-qod` CLI |
| `tests/` | Unit tests, database integration tests, and the fixture network (`tests/fixtures/`) |
| `docs/` | Data dictionary, brief review, decisions |
| `docs/milestones/` | One walkthrough per milestone: what was built, file by file ([M0](docs/milestones/m0.md), [M1](docs/milestones/m1.md)) |

## Data and licence

Data: ANFR, *Données sur les installations radioélectriques de plus de 5 watts*,
published on [data.gouv.fr](https://www.data.gouv.fr/datasets/551d4ff3c751df55da0cd89f)
under the [Licence Ouverte / Open Licence 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/)
(Etalab). Commune contours: Etalab *contours administratifs* 2026, from IGN ADMIN EXPRESS COG,
same licence. Only public data is used. No operator-internal data, names or tools.
