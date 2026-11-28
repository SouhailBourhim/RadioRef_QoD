{{ config(indexes=[{'columns': ['release_id', 'sta_nm_anfr'], 'unique': True}]) }}

-- One row per station (an operator's installation on a support), typed.
-- STA_NM_ANFR = departement (3) + declarant code (3, = STA_NM_USER) + sequence (4),
-- e.g. 0292750005 = Finistere (029), Bouygues Telecom (275), station 0005.

select
    release_id,
    sta_nm_anfr,
    adm_id::integer as adm_id,
    {{ blank_to_null('dem_nm_comsis') }} as cartoradio_id,
    {{ fr_date('dte_implantation') }} as implantation_date,
    {{ fr_date('dte_modif') }} as last_change_date,
    {{ fr_date('dte_en_service') }} as first_in_service_date,
    {{ blank_to_null('sta_nm_user') }} as declarant_code,
    left(sta_nm_anfr, 3) as id_departement
from {{ source('anfr_raw', 'sup_station') }}
