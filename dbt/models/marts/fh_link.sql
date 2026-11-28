{{ config(indexes=[
    {'columns': ['release_id', 'sta_nm_anfr', 'aer_id'], 'unique': True},
    {'columns': ['release_id', 'far_sta_nm_anfr', 'far_aer_id']},
]) }}

-- Microwave (FH) links rebuilt from the dishes: one row per dish of the four operators,
-- with its far end when one is found (docs/radio_assumptions.md B2). ANFR declares
-- dishes, not links: a link is two dishes of the same operator, on different supports,
-- each pointing at the other:
--   angle_diff(azimuth, geodesic bearing to the other end) <= tolerance, at both ends,
--   tolerance = fh_bearing_tolerance_deg + atan(fh_position_error_m / length): integer
--   DMS seconds put each support up to ~20 m off, which matters on short hops.
-- Far end = the nearest such dish within fh_max_hop_m that shares an FH band family
-- (both ends of a hop use one band); failing that, the nearest such dish in any band,
-- with band_match = false: a geometrically exact pair whose ends declare different
-- bands means one end's frequencies are wrong.
-- KNN on the GiST index of int_fh_dishes; each lateral stays a plain ORDER BY <-> LIMIT 1.
-- Bearings are geodesic (geography), not Lambert-93 grid bearings: meridian convergence
-- reaches ~3 deg at the edges of metropolitan France, as much as the tolerance.
-- RAD_012 reads this table: dishes without a far end, band mismatches, and hops too
-- long for their band.


with matched as (
    select
        d.*,
        coalesce(same_band.far_sta_nm_anfr, any_band.far_sta_nm_anfr) as far_sta_nm_anfr,
        coalesce(same_band.far_aer_id, any_band.far_aer_id) as far_aer_id,
        coalesce(same_band.far_sup_id, any_band.far_sup_id) as far_sup_id,
        coalesce(same_band.far_azimuth_deg, any_band.far_azimuth_deg) as far_azimuth_deg,
        coalesce(same_band.far_band_families, any_band.far_band_families) as far_band_families,
        coalesce(same_band.length_m, any_band.length_m) as length_m,
        coalesce(same_band.bearing_deg, any_band.bearing_deg) as bearing_deg,
        coalesce(same_band.back_bearing_deg, any_band.back_bearing_deg) as back_bearing_deg,
        case when same_band.far_sta_nm_anfr is not null then true
             when any_band.far_sta_nm_anfr is not null then false end as band_match
    from {{ ref('int_fh_dishes') }} d
    left join lateral (
        {{ fh_far_end('o.band_families && d.band_families') }}
    ) same_band on true
    left join lateral (
        {{ fh_far_end('same_band.far_sta_nm_anfr is null') }}
    ) any_band on true
    where d.azimuth_deg is not null
)

select
    d.release_id,
    d.sta_nm_anfr,
    d.aer_id,
    d.adm_id,
    d.sup_id,
    d.azimuth_deg,
    d.height_m,
    d.band_families,
    m.far_sta_nm_anfr,
    m.far_aer_id,
    m.far_sup_id,
    m.far_azimuth_deg,
    m.far_band_families,
    round(m.length_m::numeric) as length_m,
    round(m.bearing_deg::numeric, 1) as bearing_deg,
    round({{ angle_diff('d.azimuth_deg', 'm.bearing_deg') }}, 1) as bearing_error_deg,
    round({{ angle_diff('m.far_azimuth_deg', 'm.back_bearing_deg') }}, 1) as far_bearing_error_deg,
    m.band_match,
    (select array_agg(f order by f) from unnest(d.band_families) f where f = any(m.far_band_families)) as link_band_families,
    m.far_sta_nm_anfr is not null as is_paired
from {{ ref('int_fh_dishes') }} d
left join matched m
  on m.release_id = d.release_id and m.sta_nm_anfr = d.sta_nm_anfr and m.aer_id = d.aer_id
