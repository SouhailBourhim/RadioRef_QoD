select release_id, tpo_id::integer as tpo_id, tpo_lb as owner_label
from {{ source('anfr_raw', 'sup_proprietaire') }}
