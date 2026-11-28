-- SUP_SUPPORT should have one row per (support, station) within a release.
-- Warn only: ANFR occasionally delivers exact duplicate rows (2026-10-31: 2 pairs, a
-- TOWERCAST tunnel site and an SFR rooftop). That is a data finding (DAT_002); the
-- staging model deduplicates and enforces the key as an error there.
{{ config(severity='warn') }}

select release_id, sup_id, sta_nm_anfr, count(*) as n
from {{ source('anfr_raw', 'sup_support') }}
group by release_id, sup_id, sta_nm_anfr
having count(*) > 1
