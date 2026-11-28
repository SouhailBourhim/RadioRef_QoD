-- EMR_ID is unique within a release.
select release_id, emr_id, count(*) as n
from {{ source('anfr_raw', 'sup_emetteur') }}
group by release_id, emr_id
having count(*) > 1
