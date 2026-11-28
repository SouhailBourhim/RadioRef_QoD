{{ config(indexes=[
    {'columns': ['release_id', 'sta_nm_anfr'], 'unique': True},
    {'columns': ['geom_2154'], 'type': 'gist'},
]) }}

-- Sites: one operator's site = one ANFR station, four mobile operators, metropole.
-- site_role (first rule that applies, docs/radio_assumptions.md):
--   fh_only             no mobile cell, carries microwave links
--   no_mobile           no mobile cell and no microwave link
--   indoor_underground  support inside a gallery / underground / tunnel (nature 8, 9, 10),
--                       a negative support or antenna height, or only indoor antennas
--   island              commune on a small island without a fixed link (seed island_communes)
--   macro               every other site

with cells as (
    select release_id, sta_nm_anfr,
           count(*) as n_cells,
           count(*) filter (where status = 'radiating') as n_cells_radiating,
           count(*) filter (where status = 'authorised') as n_cells_authorised,
           count(*) filter (where antenna_role = 'indoor') as n_cells_indoor,
           array_agg(distinct layer order by layer) filter (where status = 'radiating') as radiating_layers
    from {{ ref('cell') }}
    group by 1, 2
),

antennas as (
    select release_id, sta_nm_anfr,
           count(*) as n_antennas,
           count(*) filter (where antenna_role = 'fh_dish') as n_fh_dishes,
           min(height_m) as min_antenna_height_m,
           max(height_m) as max_antenna_height_m
    from {{ ref('antenna') }}
    group by 1, 2
),

sectors as (
    select release_id, sta_nm_anfr, count(*) as n_sectors
    from {{ ref('sector') }}
    group by 1, 2
)

select
    s.release_id,
    s.sta_nm_anfr,
    s.adm_id,
    op.operator_name,
    s.main_sup_id as sup_id,
    s.nat_id,
    n.nature_label,
    s.support_height_m,
    s.com_code,
    s.departement,
    env.density_level,
    env.environment,
    coalesce(sec.n_sectors, 0) as n_sectors,
    coalesce(c.n_cells, 0) as n_cells,
    coalesce(c.n_cells_radiating, 0) as n_cells_radiating,
    coalesce(c.n_cells_authorised, 0) as n_cells_authorised,
    c.radiating_layers,
    coalesce(a.n_antennas, 0) as n_antennas,
    coalesce(a.n_fh_dishes, 0) as n_fh_dishes,
    a.min_antenna_height_m,
    a.max_antenna_height_m,
    case
        when coalesce(c.n_cells, 0) = 0 and coalesce(a.n_fh_dishes, 0) > 0 then 'fh_only'
        when coalesce(c.n_cells, 0) = 0 then 'no_mobile'
        when s.nat_id in (8, 9, 10) or s.support_height_m < 0 or a.min_antenna_height_m < 0
             or c.n_cells_indoor = c.n_cells then 'indoor_underground'
        when isl.com_code is not null then 'island'
        else 'macro'
    end as site_role,
    s.lat,
    s.lon,
    s.geom_2154
from {{ ref('int_station_scope') }} s
left join cells c on c.release_id = s.release_id and c.sta_nm_anfr = s.sta_nm_anfr
left join antennas a on a.release_id = s.release_id and a.sta_nm_anfr = s.sta_nm_anfr
left join sectors sec on sec.release_id = s.release_id and sec.sta_nm_anfr = s.sta_nm_anfr
left join {{ ref('site_environment') }} env on env.release_id = s.release_id and env.sta_nm_anfr = s.sta_nm_anfr
left join {{ ref('island_communes') }} isl on isl.com_code = s.com_code
left join {{ ref('stg_anfr__operators') }} op on op.release_id = s.release_id and op.adm_id = s.adm_id
left join {{ ref('stg_anfr__natures') }} n on n.release_id = s.release_id and n.nat_id = s.nat_id
