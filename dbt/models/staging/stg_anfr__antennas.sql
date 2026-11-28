{{ config(indexes=[
    {'columns': ['release_id', 'sta_nm_anfr', 'aer_id'], 'unique': True},
    {'columns': ['release_id', 'aer_id']},
]) }}

-- One row per antenna record of a station, typed. The key is (sta_nm_anfr, aer_id):
-- aer_id alone repeats across the stations of operators sharing a physical antenna.

select
    release_id,
    sta_nm_anfr,
    aer_id::bigint as aer_id,
    tae_id::integer as tae_id,
    {{ fr_decimal('aer_nb_dimension') }} as dimension_m,
    case {{ blank_to_null('aer_fg_rayon') }} when 'D' then true when 'N' then false end as is_directional,
    -- 360 and 0 are the same bearing.
    mod({{ fr_decimal('aer_nb_azimut') }}, 360) as azimuth_deg,
    {{ fr_decimal('aer_nb_alt_bas') }} as height_m,
    sup_id::bigint as sup_id
from {{ source('anfr_raw', 'sup_antenne') }}
