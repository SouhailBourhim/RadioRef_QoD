-- BAN_ID is unique within a release.
select release_id, ban_id, count(*) as n
from {{ source('anfr_raw', 'sup_bande') }}
group by release_id, ban_id
having count(*) > 1
