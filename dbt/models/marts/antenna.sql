{{ config(indexes=[
    {'columns': ['release_id', 'sta_nm_anfr', 'aer_id'], 'unique': True},
    {'columns': ['release_id', 'aer_id']},
]) }}

-- Antenna records of the four mobile operators' stations (metropole). Key
-- (release_id, sta_nm_anfr, aer_id). antenna_role (docs/radio_assumptions.md):
--   fh_dish    dish type (TAE 17), or carries FH and no mobile system
--   indoor     ceiling globe, radiating cable, indoor antenna (TAE 51, 60, 59)
--   omni       not directional
--   aas        steerable-beam antenna (TAE 79), i.e. NR 3500 massive MIMO
--   panel_aas  all-in-one panel + steerable beam (TAE 80)
--   panel      any other directional antenna carrying a mobile system
--   other      directional, carrying no mobile and no FH system

with emitters as (
    select release_id, sta_nm_anfr, aer_id,
           bool_or(is_mobile) as carries_mobile,
           bool_or(is_fh) as carries_fh,
           count(*) filter (where is_mobile) as n_mobile_emitters,
           string_agg(distinct technology || coalesce(band_label, ''), ' ' order by technology || coalesce(band_label, ''))
               filter (where is_mobile) as systems
    from {{ ref('int_emitters_enriched') }}
    group by 1, 2, 3
)

select
    a.release_id,
    a.sta_nm_anfr,
    a.aer_id,
    sc.adm_id,
    a.sup_id,
    a.tae_id,
    t.antenna_type_label,
    a.dimension_m,
    a.is_directional,
    a.azimuth_deg,
    a.height_m,
    coalesce(e.carries_mobile, false) as carries_mobile,
    coalesce(e.carries_fh, false) as carries_fh,
    coalesce(e.n_mobile_emitters, 0) as n_mobile_emitters,
    e.systems,
    case
        when a.tae_id = 17 or (coalesce(e.carries_fh, false) and not coalesce(e.carries_mobile, false)) then 'fh_dish'
        when a.tae_id in (51, 59, 60) then 'indoor'
        when not coalesce(a.is_directional, a.azimuth_deg is not null) then 'omni'
        when not coalesce(e.carries_mobile, false) then 'other'
        when a.tae_id = 79 then 'aas'
        when a.tae_id = 80 then 'panel_aas'
        else 'panel'
    end as antenna_role
from {{ ref('stg_anfr__antennas') }} a
join {{ ref('int_station_scope') }} sc
  on sc.release_id = a.release_id and sc.sta_nm_anfr = a.sta_nm_anfr
left join emitters e
  on e.release_id = a.release_id and e.sta_nm_anfr = a.sta_nm_anfr and e.aer_id = a.aer_id
left join {{ ref('stg_anfr__antenna_types') }} t
  on t.release_id = a.release_id and t.tae_id = a.tae_id
