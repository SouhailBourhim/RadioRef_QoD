-- STA_NM_ANFR is unique within a release.
select release_id, sta_nm_anfr, count(*) as n
from {{ source('anfr_raw', 'sup_station') }}
group by release_id, sta_nm_anfr
having count(*) > 1
