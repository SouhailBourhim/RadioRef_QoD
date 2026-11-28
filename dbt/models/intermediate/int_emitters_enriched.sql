{{ config(indexes=[
    {'columns': ['release_id', 'emr_id'], 'unique': True},
    {'columns': ['release_id', 'sta_nm_anfr', 'aer_id']},
]) }}

-- Every emitter with its operator and what its system label means (seed system_map).
-- Unknown or missing labels get technology 'UNKNOWN' and are not mobile.

select
    e.release_id,
    e.emr_id,
    e.sta_nm_anfr,
    e.aer_id,
    st.adm_id,
    e.system_label,
    coalesce(m.technology, 'UNKNOWN') as technology,
    m.band_label,
    m.band_3gpp as expected_band_3gpp,
    coalesce(m.service_family, 'unknown') as service_family,
    coalesce(m.is_mobile, false) as is_mobile,
    coalesce(m.is_fh, false) as is_fh,
    coalesce(m.is_experimental, false) as is_experimental,
    e.in_service_date,
    e.status
from {{ ref('stg_anfr__emitters') }} e
left join {{ ref('stg_anfr__stations') }} st
  on st.release_id = e.release_id and st.sta_nm_anfr = e.sta_nm_anfr
left join {{ ref('system_map') }} m
  on m.system_label = e.system_label
