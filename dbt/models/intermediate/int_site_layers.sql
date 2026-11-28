{{ config(indexes=[
    {'columns': ['release_id', 'adm_id', 'layer', 'geom_2154'], 'type': 'gist'},
]) }}

-- Macro sites radiating each layer, one row per (site, layer): the input of the
-- nearest-neighbour search in inter_site_distance. The GiST index (btree_gist) lets the
-- search filter on release, operator and layer while ordering by distance.

select distinct
    s.release_id,
    s.sta_nm_anfr,
    s.adm_id,
    c.layer,
    s.environment,
    s.geom_2154
from {{ ref('site') }} s
join {{ ref('cell') }} c
  on c.release_id = s.release_id and c.sta_nm_anfr = s.sta_nm_anfr
where s.site_role = 'macro'
  and c.status = 'radiating'
  and not c.is_experimental
