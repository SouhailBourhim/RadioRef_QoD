{{ config(indexes=[
    {'columns': ['release_id', 'cell_id'], 'unique': True},
    {'columns': ['release_id', 'sta_nm_anfr']},
    {'columns': ['release_id', 'sector_id']},
]) }}

-- Cells: one mobile emitter = one system (technology + band) on one antenna, hence on
-- one sector. Four mobile operators, metropolitan France.
--   status        radiating (in service at the extract date) / authorised (not yet)
--   sector_id     null for cells on omni or indoor antennas, or without an antenna record
--   sharing_type  pooled_carrier  a DL/TDD block declared identically by >= 2 operators on
--                                 the same support (4-operator New Deal / DCC carriers)
--                 shared_antenna  carried by a physical antenna shared with another operator
--                 own             otherwise

select
    e.release_id,
    e.emr_id as cell_id,
    e.sta_nm_anfr,
    e.adm_id,
    e.aer_id,
    a.sup_id,
    sc.sector_id,
    e.system_label,
    e.technology,
    e.band_label,
    e.technology || e.band_label as layer,
    e.expected_band_3gpp as band_3gpp,
    e.is_experimental,
    e.status,
    e.in_service_date,
    a.antenna_role,
    a.azimuth_deg,
    a.height_m,
    a.antenna_role is not null as has_antenna,
    w.dl_mhz,
    coalesce(w.n_dl_blocks, 0) as n_dl_blocks,
    case
        when w.is_pooled then 'pooled_carrier'
        when pa.is_shared then 'shared_antenna'
        else 'own'
    end as sharing_type
from {{ ref('int_emitters_enriched') }} e
join {{ ref('int_station_scope') }} st
  on st.release_id = e.release_id and st.sta_nm_anfr = e.sta_nm_anfr
left join {{ ref('antenna') }} a
  on a.release_id = e.release_id and a.sta_nm_anfr = e.sta_nm_anfr and a.aer_id = e.aer_id
left join {{ ref('int_sector_clusters') }} sc
  on sc.release_id = e.release_id and sc.sta_nm_anfr = e.sta_nm_anfr and sc.aer_id = e.aer_id
left join {{ ref('physical_antenna') }} pa
  on pa.release_id = e.release_id and pa.aer_id = e.aer_id
left join {{ ref('int_cell_blocks') }} w
  on w.release_id = e.release_id and w.emr_id = e.emr_id
where e.is_mobile
