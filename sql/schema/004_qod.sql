-- QoD checks: definitions, runs, results, exceptions. Idempotent (make schema).
-- The check runner (src/radioref_qod/checks/) writes these tables; checks themselves are
-- read-only SELECTs in sql/checks/ (decision D011).

-- Release a check is run for. The runner sets it per check (set local qod.release_id);
-- in a SQL editor: set qod.release_id = '2026-10-31'; then run any check file as is.
create or replace function qod.release_id()
returns date
language sql
stable
as $$ select current_setting('qod.release_id')::date $$;

comment on function qod.release_id() is
    'Release under check, from the qod.release_id setting. Checks filter with release_id = qod.release_id().';

-- One row per check, upserted from the check file header on every run.
create table if not exists qod.check_def (
    check_id        text primary key,           -- e.g. RAD_003, the file name without .sql
    family          text not null,              -- data | radio
    dimension       text not null,              -- completeness | validity | uniqueness | integrity | consistency | plausibility
    severity        text not null,              -- low | medium | high
    title_fr        text not null,
    description_fr  text not null,
    radio_impact_fr text not null,
    entity          text not null,              -- entity type the check reports on
    file_path       text not null,              -- relative to the repository root
    sql_sha256      text not null,              -- of the whole file, to tell which version produced a result
    updated_at      timestamptz not null default now()
);

create table if not exists qod.run (
    run_id      bigint generated always as identity primary key,
    release_id  date not null,
    started_at  timestamptz not null default now(),
    finished_at timestamptz,
    status      text not null default 'running',  -- running | ok | partial (some checks failed) | failed
    git_sha     text,
    args        jsonb                             -- CLI arguments: family, only
);

create table if not exists qod.check_run (
    run_id      bigint not null references qod.run on delete cascade,
    check_id    text not null references qod.check_def,
    sql_sha256  text not null,
    status      text not null,                    -- ok | error
    n_results   integer,
    n_waived    integer,
    duration_ms integer,
    error       text,
    primary key (run_id, check_id)
);

-- Validated genuine configurations (or accepted findings): results with a matching
-- fingerprint are kept but marked with the exception, until valid_until.
create table if not exists qod.exception (
    exception_id bigint generated always as identity primary key,
    check_id     text not null references qod.check_def,
    entity_key   text not null,
    fingerprint  text not null,
    reason       text not null,
    author       text not null,
    created_at   timestamptz not null default now(),
    valid_until  date                             -- null = no expiry
);

create index if not exists exception_fingerprint_idx on qod.exception (fingerprint);

create table if not exists qod.result (
    run_id       bigint not null references qod.run on delete cascade,
    check_id     text not null references qod.check_def,
    release_id   date not null,
    entity_type  text not null,
    entity_key   text not null,
    -- md5(check_id|entity_type|entity_key): no release in it, so a finding keeps its
    -- fingerprint from one release to the next (lifecycle new / persisting / resolved, M5).
    fingerprint  text not null,
    details      jsonb,
    exception_id bigint references qod.exception,
    primary key (run_id, check_id, entity_type, entity_key)
);

create index if not exists result_release_check_idx on qod.result (release_id, check_id);
create index if not exists result_fingerprint_idx on qod.result (fingerprint);

comment on table qod.check_def is 'Check catalog, upserted from the sql/checks/*.sql headers.';
comment on table qod.run is 'One execution of the check runner for one release.';
comment on table qod.check_run is 'Outcome of each check in a run (ok or error, counts, duration).';
comment on table qod.result is 'Findings: one row per run, check and entity. details holds the evidence.';
comment on table qod.exception is 'Waived findings (genuine configurations), matched on fingerprint, with reason, author and expiry.';
