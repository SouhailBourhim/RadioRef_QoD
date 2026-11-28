{{ config(indexes=[{'columns': ['release_id', 'sta_nm_anfr'], 'unique': True}]) }}

-- Stations of the four mobile operators in metropolitan France, with their main support.
-- A few stations span several supports (tunnels, distributed indoor systems): the main
-- support is the one carrying most of the station's antennas (ties: smallest sup_id),
-- or the smallest support of the station when it has no antenna.

with antenna_supports as (
    select release_id, sta_nm_anfr, sup_id, count(*) as n_antennas
    from {{ ref('stg_anfr__antennas') }}
    group by 1, 2, 3
),

declared_supports as (
    select release_id, sta_nm_anfr, sup_id, 0 as n_antennas
    from {{ ref('stg_anfr__supports') }}
),

ranked as (
    select release_id, sta_nm_anfr, sup_id,
           row_number() over (partition by release_id, sta_nm_anfr
                              order by sum(n_antennas) desc, sup_id) as rn
    from (select * from antenna_supports union all select * from declared_supports) s
    group by release_id, sta_nm_anfr, sup_id
),

main_support as (
    select release_id, sta_nm_anfr, sup_id
    from ranked
    where rn = 1
)

select
    st.release_id,
    st.sta_nm_anfr,
    st.adm_id,
    ms.sup_id as main_sup_id,
    su.nat_id,
    su.support_height_m,
    su.com_code,
    su.departement,
    su.geom_2154,
    su.lat,
    su.lon
from {{ ref('stg_anfr__stations') }} st
join main_support ms
  on ms.release_id = st.release_id and ms.sta_nm_anfr = st.sta_nm_anfr
-- The support row of the main support; when the station is not declared on it (antenna
-- on another station's support), any support row with that sup_id gives the location.
join lateral (
    select s.*
    from {{ ref('stg_anfr__supports') }} s
    where s.release_id = st.release_id and s.sup_id = ms.sup_id
    order by (s.sta_nm_anfr = st.sta_nm_anfr) desc
    limit 1
) su on true
where st.adm_id in {{ mobile_operators() }}
  and su.is_metropole
