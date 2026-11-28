{{ config(indexes=[
    {'columns': ['release_id', 'sector_id'], 'unique': True},
    {'columns': ['release_id', 'sta_nm_anfr']},
]) }}

-- Sectors: one row per azimuth cluster of a station (int_sector_clusters).
-- sector_id = station + '-' + smallest AER_ID of the sector: stable while that antenna
-- stays. sector_no numbers the station's sectors clockwise from north (1, 2, 3...).
-- aas_offset_deg: angle between the steerable-beam (NR 3500) antenna(s) and the passive
-- panel(s) of the sector, read by RAD_009 (a 5-30 degree offset suggests an azimuth typo).

with clusters as (
    select
        release_id,
        sector_id,
        sta_nm_anfr,
        array_agg(aer_id order by aer_id) as aer_ids,
        count(*) as n_antennas,
        {{ circular_mean('azimuth_deg') }} as azimuth_deg,
        {{ circular_mean('azimuth_deg', "antenna_role = 'aas'") }} as aas_azimuth_deg,
        {{ circular_mean('azimuth_deg', "antenna_role in ('panel', 'panel_aas')") }} as panel_azimuth_deg,
        bool_or(antenna_role in ('aas', 'panel_aas')) as has_aas,
        bool_or(antenna_role in ('panel', 'panel_aas')) as has_panel
    from {{ ref('int_sector_clusters') }}
    group by 1, 2, 3
),

spread as (
    select c.release_id, c.sector_id,
           max({{ angle_diff('s.azimuth_deg', 'c.azimuth_deg') }}) as azimuth_spread_deg
    from clusters c
    join {{ ref('int_sector_clusters') }} s
      on s.release_id = c.release_id and s.sector_id = c.sector_id
    group by 1, 2
)

select
    c.release_id,
    c.sector_id,
    c.sta_nm_anfr,
    sc.adm_id,
    row_number() over (partition by c.release_id, c.sta_nm_anfr order by c.azimuth_deg) as sector_no,
    round(c.azimuth_deg, 1) as azimuth_deg,
    round(s.azimuth_spread_deg, 1) as azimuth_spread_deg,
    c.n_antennas,
    c.aer_ids,
    c.has_panel,
    c.has_aas,
    round(c.aas_azimuth_deg, 1) as aas_azimuth_deg,
    round(c.panel_azimuth_deg, 1) as panel_azimuth_deg,
    round({{ angle_diff('c.aas_azimuth_deg', 'c.panel_azimuth_deg') }}, 1) as aas_offset_deg
from clusters c
join spread s on s.release_id = c.release_id and s.sector_id = c.sector_id
join {{ ref('int_station_scope') }} sc on sc.release_id = c.release_id and sc.sta_nm_anfr = c.sta_nm_anfr
