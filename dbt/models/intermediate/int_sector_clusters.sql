{{ config(indexes=[{'columns': ['release_id', 'sta_nm_anfr', 'aer_id'], 'unique': True}]) }}

-- Sector clustering (docs/decisions.md D009). A sector is a direction served from a
-- station: its directional mobile antennas (panel, aas, panel_aas) grouped by azimuth.
--
-- Per station, antennas are sorted by azimuth; a new cluster starts where the gap to the
-- previous antenna exceeds the tolerance. Because azimuths are circular, the last
-- cluster joins the first when they are within the tolerance across north (e.g. 355 and
-- 5 degrees). Single linkage: a chain of small gaps can make a wide sector, which the
-- sector's azimuth spread reveals.

{% set tol = var('sector_azimuth_tolerance_deg') %}

with eligible as (
    select release_id, sta_nm_anfr, aer_id, azimuth_deg, antenna_role
    from {{ ref('antenna') }}
    where antenna_role in ('panel', 'aas', 'panel_aas')
      and azimuth_deg is not null
),

ordered as (
    select *,
           azimuth_deg - lag(azimuth_deg) over w as gap
    from eligible
    window w as (partition by release_id, sta_nm_anfr order by azimuth_deg, aer_id)
),

numbered as (
    select *,
           sum(case when gap is null or gap > {{ tol }} then 1 else 0 end)
               over (partition by release_id, sta_nm_anfr order by azimuth_deg, aer_id
                     rows unbounded preceding) as cluster_no
    from ordered
),

station_bounds as (
    select release_id, sta_nm_anfr,
           min(azimuth_deg) as min_az, max(azimuth_deg) as max_az, max(cluster_no) as n_clusters
    from numbered
    group by 1, 2
),

merged as (
    select
        n.release_id,
        n.sta_nm_anfr,
        n.aer_id,
        n.azimuth_deg,
        n.antenna_role,
        case
            when b.n_clusters > 1 and b.min_az + 360 - b.max_az <= {{ tol }} and n.cluster_no = b.n_clusters
                then 1
            else n.cluster_no
        end as cluster_no
    from numbered n
    join station_bounds b on b.release_id = n.release_id and b.sta_nm_anfr = n.sta_nm_anfr
)

-- sector_id = station + '-' + smallest AER_ID of the cluster.
select
    *,
    sta_nm_anfr || '-' || min(aer_id) over (partition by release_id, sta_nm_anfr, cluster_no) as sector_id
from merged
