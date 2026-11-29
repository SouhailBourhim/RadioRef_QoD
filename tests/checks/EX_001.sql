-- id: EX_001
-- family: radio
-- dimension: plausibility
-- severity: low
-- title_fr: Exemple : site avec un nombre de secteurs inhabituel
-- description_fr: Site macro déclarant plus de 6 secteurs. Check d'exemple du format,
--   utilisé par les tests du runner ; il ne fait pas partie du catalogue.
-- radio_impact_fr: Un nombre de secteurs très élevé signale souvent des antennes mal
--   regroupées ou des azimuts erronés, qui faussent les prédictions de couverture.
-- entity: site
--
-- Contract (docs/specs/checks/README.md): return exactly entity_type, entity_key, details
-- (jsonb), one row per entity, for the release qod.release_id().
select
    'site' as entity_type,
    s.sta_nm_anfr as entity_key,
    jsonb_build_object(
        'operator', s.operator_name,
        'n_sectors', s.n_sectors,
        'radiating_layers', s.radiating_layers
    ) as details
from ref.site as s
where
    s.release_id = qod.release_id()
    and s.site_role = 'macro'
    and s.n_sectors > 6
order by s.sta_nm_anfr;
