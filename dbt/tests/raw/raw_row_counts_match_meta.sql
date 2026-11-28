-- Every loaded release has exactly the row counts recorded in meta.release at load time,
-- and every release in meta.release has data in all raw tables.
with actual as (
    select 'sup_support' as table_name, release_id, count(*) as n from {{ source('anfr_raw', 'sup_support') }} group by release_id
    union all select 'sup_station', release_id, count(*) from {{ source('anfr_raw', 'sup_station') }} group by release_id
    union all select 'sup_antenne', release_id, count(*) from {{ source('anfr_raw', 'sup_antenne') }} group by release_id
    union all select 'sup_emetteur', release_id, count(*) from {{ source('anfr_raw', 'sup_emetteur') }} group by release_id
    union all select 'sup_bande', release_id, count(*) from {{ source('anfr_raw', 'sup_bande') }} group by release_id
    union all select 'sup_nature', release_id, count(*) from {{ source('anfr_raw', 'sup_nature') }} group by release_id
    union all select 'sup_exploitant', release_id, count(*) from {{ source('anfr_raw', 'sup_exploitant') }} group by release_id
    union all select 'sup_proprietaire', release_id, count(*) from {{ source('anfr_raw', 'sup_proprietaire') }} group by release_id
    union all select 'sup_type_antenne', release_id, count(*) from {{ source('anfr_raw', 'sup_type_antenne') }} group by release_id
),
expected as (
    select r.release_id, c.key as table_name, c.value::bigint as n
    from {{ source('meta', 'release') }} r
    cross join lateral jsonb_each_text(r.row_counts) c
)
select coalesce(e.release_id, a.release_id) as release_id,
       coalesce(e.table_name, a.table_name) as table_name,
       e.n as expected_rows,
       a.n as actual_rows
from expected e
full join actual a on a.release_id = e.release_id and a.table_name = e.table_name
where e.n is distinct from a.n
