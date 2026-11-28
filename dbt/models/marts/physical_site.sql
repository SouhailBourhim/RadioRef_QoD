{{ config(indexes=[
    {'columns': ['release_id', 'sup_id'], 'unique': True},
    {'columns': ['geom_2154'], 'type': 'gist'},
]) }}

-- Physical sites: one ANFR support (SUP_ID) carrying antennas of the mobile operators,
-- with the operators present. Distinct supports closer than 50 m are grouped in one
-- location cluster (ST_ClusterDBSCAN, eps 50 m: coordinates are only +/-30 m precise);
-- location_id = smallest sup_id of the cluster.

with supports as (
    select
        a.release_id,
        a.sup_id,
        array_agg(distinct a.adm_id order by a.adm_id) as operators,
        count(distinct a.adm_id) as n_operators,
        count(distinct a.sta_nm_anfr) as n_stations,
        count(*) as n_antennas
    from {{ ref('antenna') }} a
    group by 1, 2
),

located as (
    select s.*, loc.nat_id, loc.support_height_m, loc.com_code, loc.departement, loc.geom_2154
    from supports s
    join lateral (
        select u.nat_id, u.support_height_m, u.com_code, u.departement, u.geom_2154
        from {{ ref('stg_anfr__supports') }} u
        where u.release_id = s.release_id and u.sup_id = s.sup_id
        limit 1
    ) loc on true
),

clustered as (
    select *,
           st_clusterdbscan(geom_2154, eps := 50, minpoints := 1)
               over (partition by release_id) as cluster_no
    from located
)

select
    release_id,
    sup_id,
    min(sup_id) over (partition by release_id, cluster_no) as location_id,
    operators,
    n_operators,
    n_stations,
    n_antennas,
    nat_id,
    support_height_m,
    com_code,
    departement,
    geom_2154
from clustered
