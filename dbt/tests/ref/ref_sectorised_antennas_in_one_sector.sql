-- Every directional mobile antenna with an azimuth belongs to exactly one sector, and
-- every clustered antenna is one of those.
with eligible as (
    select release_id, sta_nm_anfr, aer_id
    from {{ ref('antenna') }}
    where antenna_role in ('panel', 'aas', 'panel_aas') and azimuth_deg is not null
),
clustered as (
    select release_id, sta_nm_anfr, aer_id, count(distinct sector_id) as n_sectors
    from {{ ref('int_sector_clusters') }}
    group by 1, 2, 3
)
select coalesce(e.release_id, c.release_id) as release_id,
       coalesce(e.sta_nm_anfr, c.sta_nm_anfr) as sta_nm_anfr,
       coalesce(e.aer_id, c.aer_id) as aer_id,
       c.n_sectors
from eligible e
full join clustered c
  on c.release_id = e.release_id and c.sta_nm_anfr = e.sta_nm_anfr and c.aer_id = e.aer_id
where e.aer_id is null or c.aer_id is null or c.n_sectors <> 1
