{{ config(indexes=[{'columns': ['release_id', 'sta_nm_anfr'], 'unique': True}]) }}

-- Environment of each site, from the INSEE 7-level commune density grid (method 2025,
-- geography 2026) on the commune of its main support. ANFR codes that are not current
-- communes (Paris / Lyon / Marseille arrondissements, delegated or merged communes) go
-- through commune_passage first. environment is the 4-class grouping used by the
-- propagation models (docs/radio_assumptions.md).

select
    s.release_id,
    s.sta_nm_anfr,
    s.com_code,
    coalesce(p.com_code, s.com_code) as grid_com_code,
    g.com_name,
    g.density_level,
    g.density_label,
    case
        when g.density_level = 1 then 'dense_urban'
        when g.density_level = 2 then 'urban'
        when g.density_level in (3, 4) then 'suburban'
        when g.density_level in (5, 6, 7) then 'rural'
    end as environment
from {{ ref('int_station_scope') }} s
left join {{ ref('commune_passage') }} p on p.old_code = s.com_code
left join {{ ref('insee_density_grid') }} g on g.com_code = coalesce(p.com_code, s.com_code)
