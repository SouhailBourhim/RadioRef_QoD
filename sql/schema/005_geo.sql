-- Reference geography. Idempotent (make schema). Loaded by `radioref-qod geo communes`.

create schema if not exists geo;
comment on schema geo is 'Reference geography (commune contours), loaded from public files.';

-- Commune contours, COG 2026 (Etalab "contours administratifs", derived from IGN
-- ADMIN EXPRESS COG, simplified to 5 m). One row per commune, plus the Paris / Lyon /
-- Marseille arrondissements (kind = arrondissement, parent_com_code = the commune).
create table if not exists geo.commune (
    com_code        text primary key,
    com_name        text not null,
    departement     text,
    kind            text not null,          -- commune | arrondissement
    parent_com_code text,                   -- arrondissements: their commune
    is_metropole    boolean not null,
    geom_4326       geometry(MultiPolygon, 4326) not null,
    geom_2154       geometry(MultiPolygon, 2154)  -- metropole only (Lambert-93)
);

create index if not exists commune_geom_2154_idx on geo.commune using gist (geom_2154);

comment on table geo.commune is
    'Commune contours COG 2026 (Etalab contours administratifs 5 m, from IGN ADMIN EXPRESS COG; Licence Ouverte 2.0).';
