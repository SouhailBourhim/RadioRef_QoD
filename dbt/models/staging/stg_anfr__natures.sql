select release_id, nat_id::integer as nat_id, nat_lb_nom as nature_label
from {{ source('anfr_raw', 'sup_nature') }}
