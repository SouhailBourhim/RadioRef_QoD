-- Labels are not unique (Cierge/Perche is both 18 and 34): always join on tae_id.
select release_id, tae_id::integer as tae_id, tae_lb as antenna_type_label
from {{ source('anfr_raw', 'sup_type_antenne') }}
