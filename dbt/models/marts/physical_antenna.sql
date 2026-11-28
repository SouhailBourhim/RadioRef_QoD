{{ config(indexes=[{'columns': ['release_id', 'aer_id'], 'unique': True}]) }}

-- One physical antenna = one AER_ID. Operators sharing an antenna (RAN sharing such as
-- the Crozon agreement between Bouygues and SFR, or 4-operator New Deal / DCC sites)
-- each declare it under their own station with the same AER_ID.
-- Only antennas with at least one record of a mobile operator in scope are listed.

with records as (
    select a.release_id, a.aer_id, a.sta_nm_anfr, a.sup_id, a.azimuth_deg, st.adm_id
    from {{ ref('stg_anfr__antennas') }} a
    join {{ ref('stg_anfr__stations') }} st
      on st.release_id = a.release_id and st.sta_nm_anfr = a.sta_nm_anfr
),

in_scope as (
    select distinct release_id, aer_id from {{ ref('antenna') }}
)

select
    r.release_id,
    r.aer_id,
    min(r.sup_id) as sup_id,
    count(distinct r.sup_id) as n_supports,
    count(*) as n_stations,
    array_agg(distinct r.adm_id order by r.adm_id) as operators,
    count(distinct r.adm_id) as n_operators,
    count(distinct r.adm_id) > 1 as is_shared,
    max(r.azimuth_deg) - min(r.azimuth_deg) as azimuth_range_deg
from records r
join in_scope s on s.release_id = r.release_id and s.aer_id = r.aer_id
group by r.release_id, r.aer_id
