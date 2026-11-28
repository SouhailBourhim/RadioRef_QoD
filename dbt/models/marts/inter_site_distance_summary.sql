-- Inter-site distance percentiles per operator, layer and environment (nearest site of
-- the same operator on the same layer). The reference values for "too far" / "too
-- close" in the coverage checks.

select
    release_id,
    adm_id,
    layer,
    environment,
    count(*) as n_sites,
    percentile_disc(0.10) within group (order by d1_m) as p10_m,
    percentile_disc(0.50) within group (order by d1_m) as p50_m,
    percentile_disc(0.90) within group (order by d1_m) as p90_m,
    percentile_disc(0.99) within group (order by d1_m) as p99_m
from {{ ref('inter_site_distance') }}
where d1_m is not null
group by 1, 2, 3, 4
