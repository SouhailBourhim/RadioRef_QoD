-- Release bookkeeping. Idempotent.

create table if not exists meta.release (
    release_id   date primary key,      -- extract date from the file name: 20261031-export-etalab-data.zip -> 2026-10-31
    label        text,                  -- data.gouv title of the data zip, e.g. "... novembre 2026"
    published_at timestamptz,           -- data.gouv last_modified of the data zip
    data_url     text not null,
    ref_url      text not null,
    data_sha256  text not null,
    ref_sha256   text not null,
    data_bytes   bigint,
    ref_bytes    bigint,
    row_counts   jsonb not null,        -- {"sup_bande": 4734030, ...} as loaded (= lines in each file minus header)
    source_meta  jsonb,                 -- release.json written by scripts/fetch_release.sh
    loaded_at    timestamptz not null default now()
);

comment on table meta.release is 'One row per ANFR release loaded into raw.*. A reload with the same checksums is skipped.';

-- Used by the loader inside its transaction: any mismatch aborts the whole release load.
create or replace function meta.assert_row_count(tbl regclass, expected bigint)
returns void
language plpgsql
as $$
declare
    loaded bigint;
begin
    execute format('select count(*) from %s', tbl) into loaded;
    if loaded <> expected then
        raise exception 'row count mismatch for %: loaded %, expected % (lines in file minus header)',
            tbl, loaded, expected;
    end if;
end;
$$;
