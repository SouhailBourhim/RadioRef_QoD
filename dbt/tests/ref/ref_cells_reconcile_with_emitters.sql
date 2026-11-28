-- Every mobile emitter of an in-scope station is exactly one cell, and nothing else is.
with expected as (
    select e.release_id, count(*) as n
    from {{ ref('int_emitters_enriched') }} e
    join {{ ref('int_station_scope') }} s
      on s.release_id = e.release_id and s.sta_nm_anfr = e.sta_nm_anfr
    where e.is_mobile
    group by 1
),
actual as (
    select release_id, count(*) as n from {{ ref('cell') }} group by 1
)
select coalesce(e.release_id, a.release_id) as release_id, e.n as expected, a.n as actual
from expected e
full join actual a on a.release_id = e.release_id
where e.n is distinct from a.n
