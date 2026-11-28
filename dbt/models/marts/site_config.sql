{{ config(indexes=[{'columns': ['release_id', 'sta_nm_anfr'], 'unique': True}]) }}

-- Site configuration: for each site, the number of sectors radiating each layer
-- (technology + band), counting radiating cells on sectorised antennas only, as a string
-- such as 'LTE800:3 | LTE1800:3 | NR3500:3'. Used to spot inconsistent configurations
-- (RAD_004: a layer on fewer sectors than the others).

with layers as (
    select
        release_id,
        sta_nm_anfr,
        technology,
        band_label,
        layer,
        count(distinct sector_id) as n_sectors
    from {{ ref('cell') }}
    where status = 'radiating' and sector_id is not null
    group by 1, 2, 3, 4, 5
),

ordered as (
    select *,
           case technology when 'GSM' then 1 when 'UMTS' then 2 when 'LTE' then 3 when 'NR' then 4 else 5 end as tech_order
    from layers
)

select
    o.release_id,
    o.sta_nm_anfr,
    s.adm_id,
    s.n_sectors as site_sectors,
    count(*) as n_layers,
    min(o.n_sectors) as min_layer_sectors,
    max(o.n_sectors) as max_layer_sectors,
    string_agg(o.layer || ':' || o.n_sectors, ' | ' order by o.tech_order, o.band_label::integer) as config
from ordered o
join {{ ref('site') }} s on s.release_id = o.release_id and s.sta_nm_anfr = o.sta_nm_anfr
group by o.release_id, o.sta_nm_anfr, s.adm_id, s.n_sectors
