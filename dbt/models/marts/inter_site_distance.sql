{{ config(indexes=[{'columns': ['release_id', 'sta_nm_anfr', 'layer'], 'unique': True}]) }}

-- Distance from each macro site to its 3 nearest macro sites of the same operator
-- radiating the same layer (Lambert-93 metres, KNN on the GiST index). The nearest
-- distance approximates the inter-site distance (ISD) of that layer around the site.
-- The lateral subquery must stay a plain ORDER BY <-> LIMIT (no window function), so
-- that PostgreSQL walks the index and stops after 3 rows.

with nearest as (
    select
        s.release_id, s.sta_nm_anfr, s.adm_id, s.layer, s.environment,
        n.sta_nm_anfr as neighbour, n.dist_m
    from {{ ref('int_site_layers') }} s
    cross join lateral (
        select o.sta_nm_anfr, st_distance(o.geom_2154, s.geom_2154) as dist_m
        from {{ ref('int_site_layers') }} o
        where o.release_id = s.release_id
          and o.adm_id = s.adm_id
          and o.layer = s.layer
          and o.sta_nm_anfr <> s.sta_nm_anfr
        order by o.geom_2154 <-> s.geom_2154
        limit 3
    ) n
)

select
    release_id,
    sta_nm_anfr,
    adm_id,
    layer,
    environment,
    (array_agg(neighbour order by dist_m))[1] as nearest_sta_nm_anfr,
    round(((array_agg(dist_m order by dist_m))[1])::numeric) as d1_m,
    round(((array_agg(dist_m order by dist_m))[2])::numeric) as d2_m,
    round(((array_agg(dist_m order by dist_m))[3])::numeric) as d3_m
from nearest
group by 1, 2, 3, 4, 5
