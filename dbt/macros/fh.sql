{# Far end of the FH dish `d` (an int_fh_dishes row) for ref.fh_link: the nearest dish
   o of the same operator, on another support within fh_max_hop_m, such that each one's
   azimuth is within the tolerance of the geodesic bearing to the other. extra_condition
   narrows the candidates (e.g. a shared band family). Used inside a LATERAL subquery. #}
{% macro fh_far_end(extra_condition) %}
    {%- set tol = var('fh_bearing_tolerance_deg') -%}
    {%- set pos = var('fh_position_error_m') -%}
    select
        o.sta_nm_anfr as far_sta_nm_anfr,
        o.aer_id as far_aer_id,
        o.sup_id as far_sup_id,
        o.azimuth_deg as far_azimuth_deg,
        o.band_families as far_band_families,
        st_distance(o.geog, d.geog) as length_m,
        degrees(st_azimuth(d.geog, o.geog)) as bearing_deg,
        degrees(st_azimuth(o.geog, d.geog)) as back_bearing_deg
    from {{ ref('int_fh_dishes') }} o
    where o.release_id = d.release_id
      and o.adm_id = d.adm_id
      and o.sup_id <> d.sup_id
      and o.azimuth_deg is not null
      and {{ extra_condition }}
      and st_dwithin(o.geom_2154, d.geom_2154, {{ var('fh_max_hop_m') }})
      and not st_dwithin(o.geom_2154, d.geom_2154, 1)
      and {{ angle_diff('d.azimuth_deg', 'degrees(st_azimuth(d.geog, o.geog))') }}
          <= {{ tol }} + degrees(atan({{ pos }} / st_distance(o.geom_2154, d.geom_2154)))
      and {{ angle_diff('o.azimuth_deg', 'degrees(st_azimuth(o.geog, d.geog))') }}
          <= {{ tol }} + degrees(atan({{ pos }} / st_distance(o.geom_2154, d.geom_2154)))
    order by o.geom_2154 <-> d.geom_2154
    limit 1
{% endmacro %}
