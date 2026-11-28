{{ config(indexes=[
    {'columns': ['release_id', 'ban_id'], 'unique': True},
    {'columns': ['release_id', 'emr_id']},
]) }}

-- Frequency blocks of mobile emitters, with the 3GPP band they fall in and their
-- direction (UL / DL / TDD), inferred because ANFR has no UL/DL flag.
--
-- 1. Try the band the system label implies (LTE 800 -> B20). A block inside its DL
--    range is DL, inside its UL range UL; a TDD block is TDD; an SDL band has DL only.
-- 2. Otherwise try every other band of the same technology family, then any band:
--    match_status 'other_band' (e.g. a "UMTS 2100" block in the 1900 TDD band B33).
-- 3. Otherwise 'unmatched'; blocks without frequency are 'no_frequency'.
-- FDD blocks are then paired within their emitter: a UL and a DL block of the same width
-- whose start frequencies differ by the band's duplex spacing.

with blocks as (
    select
        b.release_id, b.ban_id, b.emr_id, e.sta_nm_anfr, e.aer_id, e.adm_id,
        e.technology, e.expected_band_3gpp,
        b.f_start_mhz, b.f_end_mhz,
        b.f_end_mhz - b.f_start_mhz as width_mhz
    from {{ ref('stg_anfr__bands') }} b
    join {{ ref('int_emitters_enriched') }} e
      on e.release_id = b.release_id and e.emr_id = b.emr_id
    where e.is_mobile
),

bands as (
    select *,
           case when rat = 'NR' then 'NR' else 'LTE' end as rat_family
    from {{ ref('band_3gpp') }}
),

-- Every band a block fits in, with its direction there. Edges get 0.2 MHz of slack:
-- UMTS blocks are declared on a 0.1 MHz offset raster (e.g. 1915.1-1920.1 in B33).
candidates as (
    select
        bl.release_id, bl.ban_id, g.band_3gpp, g.duplex, g.duplex_spacing_mhz,
        case
            when g.duplex = 'TDD' then 'TDD'
            when bl.f_start_mhz >= g.dl_low_mhz - 0.2 and bl.f_end_mhz <= g.dl_high_mhz + 0.2 then 'DL'
            else 'UL'
        end as direction,
        case
            when g.band_3gpp = bl.expected_band_3gpp then 1
            when g.rat_family = case when bl.technology = 'NR' then 'NR' else 'LTE' end then 2
            else 3
        end as preference
    from blocks bl
    join bands g
      on (bl.f_start_mhz >= g.dl_low_mhz - 0.2 and bl.f_end_mhz <= g.dl_high_mhz + 0.2)
      or (bl.f_start_mhz >= g.ul_low_mhz - 0.2 and bl.f_end_mhz <= g.ul_high_mhz + 0.2)
),

best as (
    select distinct on (release_id, ban_id) *
    from candidates
    order by release_id, ban_id, preference, band_3gpp
),

classified as (
    select
        bl.*,
        bs.band_3gpp,
        bs.duplex,
        bs.duplex_spacing_mhz,
        bs.direction,
        case
            when bl.f_start_mhz is null then 'no_frequency'
            when bs.band_3gpp is null then 'unmatched'
            when bs.preference = 1 then 'expected_band'
            else 'other_band'
        end as match_status
    from blocks bl
    left join best bs on bs.release_id = bl.release_id and bs.ban_id = bl.ban_id
),

-- FDD pairs inside one emitter: DL start - UL start = duplex spacing, same width.
pairs as (
    select distinct on (dl.release_id, dl.ban_id)
        dl.release_id, dl.ban_id as dl_ban_id, ul.ban_id as ul_ban_id
    from classified dl
    join classified ul
      on ul.release_id = dl.release_id and ul.emr_id = dl.emr_id
     and ul.direction = 'UL' and dl.direction = 'DL'
     and ul.band_3gpp = dl.band_3gpp
     and abs((dl.f_start_mhz - ul.f_start_mhz) - dl.duplex_spacing_mhz) < 0.15
     and abs(dl.width_mhz - ul.width_mhz) < 0.15
    order by dl.release_id, dl.ban_id, ul.ban_id
)

select
    c.release_id, c.ban_id, c.emr_id, c.sta_nm_anfr, c.aer_id, c.adm_id, c.technology,
    c.f_start_mhz, c.f_end_mhz, c.width_mhz,
    c.expected_band_3gpp, c.band_3gpp, c.duplex, c.direction, c.match_status,
    coalesce(p_dl.ul_ban_id, p_ul.dl_ban_id) as paired_ban_id,
    case
        when c.duplex = 'FDD' then coalesce(p_dl.ul_ban_id, p_ul.dl_ban_id) is not null
    end as is_paired
from classified c
left join pairs p_dl on p_dl.release_id = c.release_id and p_dl.dl_ban_id = c.ban_id
left join (select distinct on (release_id, ul_ban_id) * from pairs order by release_id, ul_ban_id, dl_ban_id) p_ul
  on p_ul.release_id = c.release_id and p_ul.ul_ban_id = c.ban_id
