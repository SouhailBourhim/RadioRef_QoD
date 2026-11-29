# Check specs (M2)

You write each check as one file `sql/checks/<ID>.sql` (brief §15). Each spec in this folder gives you the rule, its scope, the result to return, the decoys to avoid, hints on the tables, the expected hits on the fixtures, a prototype hit count on the real data, and references.

## Suggested order
Easiest first:

1. **Data checks:** DAT_004, DAT_001, DAT_003, DAT_002, DAT_007, DAT_006, DAT_005.
2. **Licence checks:** RAD_001, RAD_015.
3. **Structure and geometry:** RAD_002, RAD_003, RAD_009, RAD_004.
4. **Microwave links:** RAD_012.

## The check contract (decision D011)

```sql
-- id: RAD_003
-- family: radio
-- dimension: consistency
-- severity: high
-- title_fr: Géométrie de secteurs incohérente
-- description_fr: Deux secteurs adjacents espacés de moins de 60°
--   ou un trou angulaire de plus de 200° sur un site d'au moins 3 secteurs.
-- radio_impact_fr: Prédictions de couverture faussées, zones non couvertes
--   ou sur-recouvrement, voisinages incorrects.
-- entity: site
select
    'site' as entity_type,
    s.sta_nm_anfr as entity_key,
    jsonb_build_object('azimuths', ...) as details
from ref.sector s
where s.release_id = qod.release_id()
...
```

### Header
- The header is the block of `-- key: value` lines at the top. All eight keys are required.
- A long value can continue on the next lines, as long as they are indented by at least two spaces after `--`.
- Allowed values:
  - **family:** `data`, `radio`;
  - **dimension:** `completeness`, `validity`, `uniqueness`, `integrity`, `consistency`, `plausibility`;
  - **severity:** `low`, `medium`, `high`;
  - **entity:** `support`, `station`, `antenna`, `emitter`, `carrier_block`, `site`, `site_layer`, `sector`, `cell`, `fh_link`.
- Each spec suggests a header. Adapt the French wording as you like.

### Release
- Filter every table on `release_id = qod.release_id()`.
- The runner sets the release before running the check.
- To run a check by hand in DBeaver, first run `set qod.release_id = '2026-10-31';`, then run the file as is.

### Result columns
- Return exactly three columns:
  - `entity_type` (text);
  - `entity_key` (text);
  - `details` (jsonb): the evidence an engineer needs, i.e. values, thresholds and the reason.
- Return one row per entity. When several sub-rules flag the same entity, merge them into one row with a list of reasons in `details`.
- The runner rejects other columns, null keys and duplicate keys.

### Entity keys
They must not depend on the release, because the fingerprint tracks a finding from one release to the next:

| entity_type | entity_key | Example |
|---|---|---|
| `support` | `sup_id` | `1121219` |
| `station`, `site` | `sta_nm_anfr` | `0292750008` |
| `antenna` | `sta_nm_anfr:aer_id` | `0292750008:3308639` |
| `emitter`, `cell` | `emr_id` (= `cell_id`) | `11396828` |
| `carrier_block` | `ban_id` | `25470349` |
| `site_layer` | `sta_nm_anfr:layer` | `0292750016:LTE1800` |
| `sector` | `sector_id` | `0292750008-3308639` |
| `fh_link` | `sta_nm_anfr:aer_id` of the dish | `0292750022:22070` |

Compare text keys with `collate "C"` whenever the order matters, e.g. `least(a collate "C", b collate "C")`.

### Rules
- **Read only:** checks only SELECT. The runner executes them in a read-only transaction with a 10-minute timeout.
- **Default scope (brief §6):** radiating cells of macro sites (`ref.site.site_role = 'macro'`, `ref.cell.status = 'radiating'`). Each spec says when a check looks wider.

## Running and testing

| Command | Does |
|---|---|
| `make checks-validate` | Checks the headers only; no database needed. |
| `make checks ONLY=DAT_004` | Runs one check on the latest release; results go to `qod.result`. |
| `make fixtures` | Rebuilds the fixture database, then runs every check on it. |
| `make test-fixtures` | Compares the fixture results with the expected hits. Each check must flag exactly its errors and none of the decoys. Precision and recall go to `output/checks_quality.md`. |
| `make checks-catalog` | Regenerates `docs/checks_catalog.md`. |
| `RADIOREF_CHECKS_DIR=/path/to/drafts make fixtures test-fixtures` | Tests drafts kept outside `sql/checks/`. |

### Inspecting results
```sql
select * from qod.result where check_id = 'DAT_004' order by run_id desc;
```

### When a finding is a genuine configuration
Record an exception:

```bash
.venv/bin/radioref-qod checks waive --check RAD_003 --entity 0292750015 --reason "..." --author you
```

## The fixture network
- **Where:** `tests/fixtures/network.py`.
- **What it holds:** 36 stations in real Bretagne communes. Each error sits on its own site. The decoys are configurations that are unusual but genuine:
  - a corridor site;
  - an underground metro site;
  - the four-operator pooled carrier;
  - LTE/NR DSS on one block;
  - antennas shared between two operators;
  - a dual-band FH dish;
  - an island site;
  - authorised emitters not yet in service;
  - a four-sector site with uneven spacing;
  - a site retiring a technology on one sector.
- **How it is loaded:** as an ANFR release, by the same loader and dbt models as the real data.
- **Expected hits:** each spec lists them. `tests/fixtures/build/expected.json` holds them all, after `make fixtures`.

## Review
When a check passes on the fixtures, tell me. I review it for:
- correctness;
- radio realism of the rule;
- edge cases;
- performance on the national data;
- its hit count against the prototype count in the spec.

A large gap in the count is not necessarily wrong, but it has to be explained. My prototypes are not in the repository.

## Specs

| ID | Title | Entity | Prototype hits, national (Bouygues Bretagne) |
|---|---|---|---|
| [DAT_001](DAT_001.md) | Données obligatoires manquantes | antenna, support, carrier_block | 4,498 (148) |
| [DAT_002](DAT_002.md) | Déclarations en double | antenna, emitter | 2,092 (4) |
| [DAT_003](DAT_003.md) | Enregistrements orphelins | antenna, emitter, carrier_block, station | 808 (30) |
| [DAT_004](DAT_004.md) | Valeurs hors domaine | antenna, support | 131 (0) |
| [DAT_005](DAT_005.md) | Support hors de sa commune | support | 39 (1) |
| [DAT_006](DAT_006.md) | Autorisation jamais mise en service | emitter | 18,294 (274) |
| [DAT_007](DAT_007.md) | Antenne plus haute que son support | antenna | 17 (0) |
| [RAD_001](RAD_001.md) | Bande non autorisée ou incohérente avec le système | cell | 385 (3) |
| [RAD_002](RAD_002.md) | Structure duplex incohérente | cell | 796 (27) |
| [RAD_003](RAD_003.md) | Géométrie de secteurs incohérente | site | 2,095 (6) |
| [RAD_004](RAD_004.md) | Configuration de site incohérente | site_layer | 2,876 (9) |
| [RAD_009](RAD_009.md) | Couche NR incohérente | antenna, site | 220 (1) |
| [RAD_012](RAD_012.md) | Faisceau hertzien sans vis-à-vis ou implausible | fh_link | 4,009 (101) |
| [RAD_015](RAD_015.md) | Déclaration sur un ancien plan de fréquences | site | 52,492 (1,107) |

Counts are for release 2026-10-31, the four operators in metropolitan France.
