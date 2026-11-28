-- An antenna record is keyed on (STA_NM_ANFR, AER_ID): AER_ID alone repeats across
-- stations that share a physical antenna, so it must never be used alone as a key.
select release_id, sta_nm_anfr, aer_id, count(*) as n
from {{ source('anfr_raw', 'sup_antenne') }}
group by release_id, sta_nm_anfr, aer_id
having count(*) > 1
