{{ config(indexes=[
    {'columns': ['release_id', 'ban_id'], 'unique': True},
    {'columns': ['release_id', 'emr_id']},
]) }}

-- Frequency blocks of the cells in scope, normalised to MHz, with the 3GPP band, the
-- direction (UL / DL / TDD) and the FDD pairing inferred in int_carrier_blocks.
-- The values are licence or pooled blocks, not individual carriers.

select cb.*
from {{ ref('int_carrier_blocks') }} cb
join {{ ref('int_station_scope') }} sc
  on sc.release_id = cb.release_id and sc.sta_nm_anfr = cb.sta_nm_anfr
