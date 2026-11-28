select release_id, adm_id::integer as adm_id, adm_lb_nom as operator_name
from {{ source('anfr_raw', 'sup_exploitant') }}
