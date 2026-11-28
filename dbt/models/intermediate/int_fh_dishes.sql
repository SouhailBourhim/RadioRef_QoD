{{ config(indexes=[
    {'columns': ['release_id', 'sta_nm_anfr', 'aer_id'], 'unique': True},
    {'columns': ['release_id', 'adm_id', 'geom_2154'], 'type': 'gist'},
]) }}

-- FH dishes of the four operators (ref.antenna role fh_dish) with their position and
-- the FH band families their emitters use (seed fh_band_family). Input of ref.fh_link.
-- A block outside every family (e.g. a GHz value declared in MHz) gets no family.

with dish_families as (
    select
        e.release_id, e.sta_nm_anfr, e.aer_id,
        array_agg(distinct f.band_family order by f.band_family) filter (where f.band_family is not null) as band_families,
        count(*) as n_fh_blocks,
        count(f.band_family) as n_fh_blocks_in_family
    from {{ ref('int_emitters_enriched') }} e
    join {{ ref('stg_anfr__bands') }} b
      on b.release_id = e.release_id and b.emr_id = e.emr_id
    left join {{ ref('fh_band_family') }} f
      on b.f_start_mhz >= f.f_low_mhz and b.f_end_mhz <= f.f_high_mhz
    where e.is_fh
    group by 1, 2, 3
)

select
    a.release_id,
    a.sta_nm_anfr,
    a.aer_id,
    a.adm_id,
    a.sup_id,
    a.azimuth_deg,
    a.height_m,
    coalesce(df.band_families, '{}') as band_families,
    coalesce(df.n_fh_blocks, 0) as n_fh_blocks,
    coalesce(df.n_fh_blocks_in_family, 0) as n_fh_blocks_in_family,
    ps.geom_2154,
    st_transform(ps.geom_2154, 4326)::geography as geog
from {{ ref('antenna') }} a
-- Position from physical_site (one row per support): joining stg_anfr__supports on
-- (release, support, station) made the planner expect 2 rows and pick a nested loop.
join {{ ref('physical_site') }} ps
  on ps.release_id = a.release_id and ps.sup_id = a.sup_id
left join dish_families df
  on df.release_id = a.release_id and df.sta_nm_anfr = a.sta_nm_anfr and df.aer_id = a.aer_id
where a.antenna_role = 'fh_dish'
  and ps.geom_2154 is not null
