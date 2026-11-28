-- Schemas and extensions. Idempotent: safe to re-run (make schema).

create extension if not exists postgis;
-- GiST indexes mixing equality columns and geometry, for nearest-neighbour searches
-- restricted to one operator and layer (ref.inter_site_distance).
create extension if not exists btree_gist;

create schema if not exists meta;  -- release bookkeeping, pipeline helpers
create schema if not exists raw;   -- ANFR files as delivered (TEXT), one partition per release
create schema if not exists ref;   -- radio model, built by dbt (M1)
create schema if not exists qod;   -- check definitions, runs, results, exceptions, proposals (M2)

comment on schema meta is 'Release bookkeeping and pipeline helpers.';
comment on schema raw is 'ANFR "installations radioélectriques > 5 W" files as delivered: TEXT columns, list-partitioned by release_id (extract date).';
comment on schema ref is 'Radio model (site, sector, cell, antenna...) built by dbt from raw.';
comment on schema qod is 'Quality checks: definitions, runs, results, exceptions, correction proposals.';
