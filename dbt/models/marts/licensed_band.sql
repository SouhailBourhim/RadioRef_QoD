-- Licensed frequency blocks per operator, compiled from ARCEP decisions in
-- dbt/seeds/licensed_bands.csv (spec: docs/specs/licensed_bands.md). Dated: a block is
-- valid from valid_from to valid_to; an empty bound is open (valid_from empty = in force
-- before the releases we hold, exact start not established). sharing = own | pooled_4op.

select
    adm_id,
    operator,
    technology,
    band_3gpp,
    duplex,
    ul_start_mhz,
    ul_end_mhz,
    dl_start_mhz,
    dl_end_mhz,
    sharing,
    valid_from,
    valid_to,
    source_url,
    source_date,
    note
from {{ ref('licensed_bands') }}
