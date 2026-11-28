{{ config(indexes=[{'columns': ['release_id', 'emr_id'], 'unique': True}]) }}

-- Per mobile emitter: downlink spectrum (DL and TDD blocks) and whether one of its
-- blocks is a pooled carrier, i.e. declared identically by at least two operators on the
-- same support (4-operator New Deal / DCC carriers). A table of its own: computed inside
-- ref.cell, the planner underestimated these rows by five orders of magnitude.

with blocks as (
    select cb.release_id, cb.emr_id, cb.adm_id, a.sup_id, cb.f_start_mhz, cb.f_end_mhz, cb.width_mhz
    from {{ ref('int_carrier_blocks') }} cb
    join {{ ref('antenna') }} a
      on a.release_id = cb.release_id and a.sta_nm_anfr = cb.sta_nm_anfr and a.aer_id = cb.aer_id
    where cb.direction in ('DL', 'TDD')
),

pooled_blocks as (
    select release_id, sup_id, f_start_mhz, f_end_mhz
    from blocks
    group by 1, 2, 3, 4
    having count(distinct adm_id) >= 2
)

select
    b.release_id,
    b.emr_id,
    sum(b.width_mhz) as dl_mhz,
    count(*) as n_dl_blocks,
    bool_or(p.sup_id is not null) as is_pooled
from blocks b
left join pooled_blocks p
  on p.release_id = b.release_id and p.sup_id = b.sup_id
 and p.f_start_mhz = b.f_start_mhz and p.f_end_mhz = b.f_end_mhz
group by 1, 2
