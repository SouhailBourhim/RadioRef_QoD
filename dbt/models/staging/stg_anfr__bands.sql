{{ config(indexes=[
    {'columns': ['release_id', 'ban_id'], 'unique': True},
    {'columns': ['release_id', 'emr_id']},
]) }}

-- One row per frequency block of an emitter, in MHz. There is no UL/DL flag: an FDD
-- carrier is two rows in any order (direction is inferred in int_carrier_blocks).

select
    release_id,
    ban_id::bigint as ban_id,
    emr_id::bigint as emr_id,
    sta_nm_anfr,
    {{ to_mhz('ban_nb_f_deb', 'ban_fg_unite') }} as f_start_mhz,
    {{ to_mhz('ban_nb_f_fin', 'ban_fg_unite') }} as f_end_mhz,
    {{ blank_to_null('ban_fg_unite') }} as unit
from {{ source('anfr_raw', 'sup_bande') }}
