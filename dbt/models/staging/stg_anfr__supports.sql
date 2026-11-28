{{ config(indexes=[
    {'columns': ['release_id', 'sta_nm_anfr']},
    {'columns': ['release_id', 'sup_id']},
    {'columns': ['geom_2154'], 'type': 'gist'},
]) }}

-- One row per support x station, typed. Exact duplicate rows delivered by ANFR (2 pairs
-- on 2026-10-31) are removed here, so (release_id, sup_id, sta_nm_anfr) is a key.

with source as (
    select * from {{ source('anfr_raw', 'sup_support') }}
),

deduplicated as (
    select distinct on (release_id, sup_id, sta_nm_anfr) *
    from source
    order by release_id, sup_id, sta_nm_anfr
),

parsed as (
    select
        release_id,
        sup_id::bigint as sup_id,
        sta_nm_anfr,
        nat_id::integer as nat_id,
        {{ blank_to_null('tpo_id') }}::integer as tpo_id,
        {{ dms_to_deg('cor_nb_dg_lat', 'cor_nb_mn_lat', 'cor_nb_sc_lat', 'cor_cd_ns_lat', 'S') }} as lat,
        {{ dms_to_deg('cor_nb_dg_lon', 'cor_nb_mn_lon', 'cor_nb_sc_lon', 'cor_cd_ew_lon', 'W') }} as lon,
        {{ fr_decimal('sup_nm_haut') }} as support_height_m,
        {{ blank_to_null('adr_lb_lieu') }} as address_place,
        concat_ws(' ', {{ blank_to_null('adr_lb_add1') }}, {{ blank_to_null('adr_lb_add2') }},
                  {{ blank_to_null('adr_lb_add3') }}) as address,
        {{ blank_to_null('adr_nm_cp') }} as postcode,
        com_cd_insee as com_code,
        -- Overseas communes start with 97 (DROM) or 98 (COM); Corsica is 2A/2B.
        case when left(com_cd_insee, 2) in ('97', '98') then left(com_cd_insee, 3)
             else left(com_cd_insee, 2) end as departement,
        left(com_cd_insee, 2) not in ('97', '98') as is_metropole
    from deduplicated
)

select
    *,
    st_setsrid(st_makepoint(lon::float8, lat::float8), 4326) as geom_4326,
    -- Lambert-93 (metres) for distances and spatial joins; metropolitan France only.
    case when is_metropole
         then st_transform(st_setsrid(st_makepoint(lon::float8, lat::float8), 4326), 2154)
    end as geom_2154
from parsed
