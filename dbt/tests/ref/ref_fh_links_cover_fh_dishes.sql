-- Every FH dish of ref.antenna has one row in ref.fh_link (paired or not): a dish lost
-- on the way (no support position) would silently escape RAD_012.
select a.release_id, a.sta_nm_anfr, a.aer_id
from {{ ref('antenna') }} a
left join {{ ref('fh_link') }} l
  on l.release_id = a.release_id and l.sta_nm_anfr = a.sta_nm_anfr and l.aer_id = a.aer_id
where a.antenna_role = 'fh_dish'
  and l.aer_id is null
