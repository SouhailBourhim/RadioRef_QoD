{{ config(indexes=[
    {'columns': ['release_id', 'emr_id'], 'unique': True},
    {'columns': ['release_id', 'sta_nm_anfr', 'aer_id']},
]) }}

-- One row per emitter (one system on one antenna), typed.
-- Status: radiating when the in-service date is set and not after the extract date;
-- authorised otherwise (no date yet, or a date in the future).

with typed as (
    select
        release_id,
        emr_id::bigint as emr_id,
        nullif({{ blank_to_null('emr_lb_systeme') }}, '0') as system_label,
        sta_nm_anfr,
        aer_id::bigint as aer_id,
        {{ fr_date('emr_dt_service') }} as in_service_date
    from {{ source('anfr_raw', 'sup_emetteur') }}
)

select
    *,
    case when in_service_date <= release_id then 'radiating' else 'authorised' end as status
from typed
